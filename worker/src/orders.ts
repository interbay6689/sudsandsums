// Webhook processing. Each event is applied in ONE D1 batch (a transaction): event row + order change
// + Kit outbox row. A repeated event_id violates the primary key, the batch rolls back, and the event
// is acknowledged without being applied again (idempotency).
import type { Env } from "./env";
import type { PaymentEvent } from "./providers/types";
import { randomToken, normalizeEmail } from "./crypto";
import { components, type Sku } from "./skus";
import { getStore, type ProductFile } from "./store";

export interface Order {
  order_id: string;
  checkout_id: string | null;
  sku: Sku;
  email: string;
  status: "paid" | "refunded";
  token: string;
  downloads: number;
}

export type Outcome = "applied" | "duplicate" | "ignored";

const now = () => new Date().toISOString();

export async function applyEvent(env: Env, provider: string, ev: PaymentEvent): Promise<{ outcome: Outcome; kitIds: number[] }> {
  const recordEvent = env.DB.prepare(
    "INSERT INTO webhook_events (event_id, provider, type, received_at) VALUES (?, ?, ?, ?)",
  ).bind(ev.eventId, provider, ev.type, now());

  const stmts: D1PreparedStatement[] = [recordEvent];
  if (ev.type === "order.paid") {
    const email = normalizeEmail(ev.email) ?? ev.email.trim().toLowerCase();
    stmts.push(
      env.DB.prepare(
        `INSERT INTO orders (order_id, provider, checkout_id, sku, email, amount_cents, status, token, created_at)
         VALUES (?, ?, ?, ?, ?, ?, 'paid', ?, ?)`,
      ).bind(ev.orderId, provider, ev.checkoutId ?? null, ev.sku, email, ev.amountCents, randomToken(), now()),
      env.DB.prepare("INSERT INTO kit_outbox (payload, next_try_at) VALUES (?, ?) RETURNING id")
        .bind(JSON.stringify({ email, add: ["buyer", `buyer-${ev.sku}`], remove: [] }), now()),
    );
  } else {
    stmts.push(
      env.DB.prepare("UPDATE orders SET status = 'refunded' WHERE order_id = ? AND status = 'paid'").bind(ev.orderId),
      env.DB.prepare(
        `INSERT INTO kit_outbox (payload, next_try_at)
         SELECT json_object('email', email, 'add', json_array('refunded'), 'remove', json_array('buyer-' || sku)), ?
         FROM orders WHERE order_id = ? AND status = 'refunded' RETURNING id`,
      ).bind(now(), ev.orderId),
    );
  }

  try {
    const res = await env.DB.batch(stmts);
    const kitIds = ((res[2]?.results ?? []) as { id: number }[]).map((r) => r.id);
    const changed = res[1]?.meta?.changes ?? 0;
    return { outcome: changed > 0 ? "applied" : "ignored", kitIds };
  } catch (e) {
    const seen = await env.DB.prepare("SELECT 1 FROM webhook_events WHERE event_id = ?").bind(ev.eventId).first();
    if (seen) return { outcome: "duplicate", kitIds: [] };
    // Same order delivered under a new event id: record the event, change nothing.
    if (ev.type === "order.paid" &&
        (await env.DB.prepare("SELECT 1 FROM orders WHERE order_id = ?").bind(ev.orderId).first())) {
      await recordEvent.run();
      return { outcome: "ignored", kitIds: [] };
    }
    throw e;
  }
}

export async function orderByCheckout(env: Env, checkoutId: string): Promise<Order | null> {
  return env.DB.prepare("SELECT * FROM orders WHERE checkout_id = ?").bind(checkoutId).first<Order>();
}

export async function orderByLookup(env: Env, email: string, orderId: string): Promise<Order | null> {
  return env.DB.prepare("SELECT * FROM orders WHERE email = ? AND order_id = ?")
    .bind(email, orderId.trim().toUpperCase()).first<Order>();
}

export interface DeliveryView {
  status: "paid" | "refunded";
  orderId: string;
  sku: Sku;
  downloadsLeft: number;
  files: { sku: string; name: string; version: string; url: string }[];
}

export const MAX_DOWNLOADS = 20;

export async function deliveryView(env: Env, o: Order): Promise<DeliveryView> {
  const files: DeliveryView["files"] = [];
  if (o.status === "paid") {
    const store = getStore(env);
    for (const sku of components(o.sku)) {
      for (const f of await store.latest(sku)) {
        files.push({ sku: f.sku, name: f.name, version: f.version,
                     url: `/download/${o.token}/${f.sku}/${encodeURIComponent(f.name)}` });
      }
    }
  }
  return { status: o.status, orderId: o.order_id, sku: o.sku,
           downloadsLeft: Math.max(0, MAX_DOWNLOADS - o.downloads), files };
}

/** GET /download/<token>/<sku>/<file>: token check, count, stream. */
export async function serveDownload(env: Env, token: string, sku: string, name: string): Promise<Response> {
  const o = await env.DB.prepare("SELECT * FROM orders WHERE token = ?").bind(token).first<Order>();
  if (!o || o.status !== "paid") return new Response("This download link is not valid.", { status: 404 });
  if (!(components(o.sku) as string[]).includes(sku)) return new Response("Not part of this order.", { status: 404 });

  const store = getStore(env);
  const file: ProductFile | undefined = (await store.latest(sku as ProductFile["sku"])).find((f) => f.name === name);
  if (!file) return new Response("File not found.", { status: 404 });

  // Count first, atomically; the limit can't be raced past.
  const counted = await env.DB.prepare(
    "UPDATE orders SET downloads = downloads + 1 WHERE token = ? AND status = 'paid' AND downloads < ? RETURNING downloads",
  ).bind(token, MAX_DOWNLOADS).first<{ downloads: number }>();
  if (!counted) {
    return new Response("This link has reached its download limit. Email hello@sudsandsums.com and we'll reset it.",
      { status: 429 });
  }
  const obj = await store.get(file);
  if (!obj) return new Response("File not found.", { status: 404 });
  const headers = new Headers({
    "Content-Type": name.endsWith(".xlsx")
      ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" : "application/octet-stream",
    "Content-Disposition": `attachment; filename="${name.replace(/"/g, "")}"`,
    "Cache-Control": "private, no-store",
    "X-Robots-Tag": "noindex",
  });
  if (obj.size) headers.set("Content-Length", String(obj.size));
  return new Response(obj.body, { headers });
}

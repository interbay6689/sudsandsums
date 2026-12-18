// Single Worker: static site, /api (checkout, webhooks, delivery, Kit), /download, and the outbox cron.
import type { Env } from "./env";
import { normalizeEmail, orderNumber, randomToken } from "./crypto";
import { enqueueKit, processOutbox } from "./kit";
import { mockCheckoutPage } from "./mockpage";
import { applyEvent, deliveryView, orderByCheckout, orderByLookup, serveDownload } from "./orders";
import { getProvider } from "./providers";
import { MOCK_SIG_HEADER, signMock } from "./providers/mock";
import { allow, pruneRateLimits } from "./ratelimit";
import { isSku, isTrade, PRICE_CENTS, type Sku } from "./skus";
import { PRIVATE_PREFIX } from "./store";

export type { Env };

const SECURITY_HEADERS: Record<string, string> = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Frame-Options": "DENY",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });
const fail = (error: string, status: number) => json({ error }, status);

async function readBody(req: Request): Promise<Record<string, unknown>> {
  const type = req.headers.get("content-type") ?? "";
  try {
    if (type.includes("application/json")) return ((await req.json()) ?? {}) as Record<string, unknown>;
    if (type.includes("form")) return Object.fromEntries(await req.formData()) as Record<string, unknown>;
  } catch { /* fall through */ }
  return {};
}

function withHeaders(res: Response, url: URL): Response {
  const headers = new Headers(res.headers);
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) headers.set(k, v);
  // Staging on workers.dev must never be indexed (the real domain replaces it at launch).
  if (url.hostname.endsWith(".workers.dev")) headers.set("X-Robots-Tag", "noindex, nofollow");
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers });
}

async function notFound(env: Env, url: URL): Promise<Response> {
  const page = await env.ASSETS.fetch(new Request(new URL("/404.html", url.origin)));
  return new Response(page.ok ? page.body : "Not found", { status: 404, headers: { "content-type": "text/html; charset=utf-8" } });
}

/** Verify -> store -> process. Used by real provider webhooks and by the mock Pay/Refund buttons. */
async function handleWebhook(env: Env, ctx: ExecutionContext, providerName: string, req: Request): Promise<Response> {
  const provider = getProvider(env);
  if (provider.name !== providerName) return fail("unknown_provider", 404);
  const ev = await provider.parseWebhook(req);
  if (!ev) return fail("invalid_signature", 401);
  const { outcome, kitIds } = await applyEvent(env, provider.name, ev);
  if (kitIds.length) ctx.waitUntil(processOutbox(env, kitIds).catch(() => undefined));
  return json({ ok: true, outcome });
}

async function api(req: Request, env: Env, ctx: ExecutionContext, url: URL): Promise<Response> {
  const path = url.pathname;
  const method = req.method;

  // Browser POSTs must come from this site (webhooks are server-to-server and signed instead).
  if (method === "POST" && !path.startsWith("/api/webhook/")) {
    const origin = req.headers.get("origin");
    if (origin && origin !== url.origin) return fail("bad_origin", 403);
  }

  let m: RegExpMatchArray | null;

  if (method === "POST" && path === "/api/checkout") {
    if (!(await allow(env, req, "checkout", 30, 3600))) return fail("rate_limited", 429);
    const b = await readBody(req);
    if (!isSku(b.sku)) return fail("unknown_sku", 400);
    const email = b.email ? normalizeEmail(b.email) : undefined;
    if (b.email && !email) return fail("invalid_email", 400);
    const provider = getProvider(env);
    const successUrl = new URL("/thank-you/", env.SITE_URL).toString();
    const { url: checkoutUrl, checkoutId } = await provider.createCheckout({ sku: b.sku, email: email ?? undefined, successUrl });
    await env.DB.prepare("INSERT INTO checkouts (checkout_id, provider, sku, created_at) VALUES (?, ?, ?, ?)")
      .bind(checkoutId, provider.name, b.sku, new Date().toISOString()).run();
    return json({ url: checkoutUrl });
  }

  if (method === "POST" && (m = path.match(/^\/api\/webhook\/([a-z]+)$/))) {
    return handleWebhook(env, ctx, m[1], req);
  }

  if (method === "GET" && (m = path.match(/^\/api\/checkout\/([A-Za-z0-9_-]{43})\/status$/))) {
    const checkout = await env.DB.prepare("SELECT 1 FROM checkouts WHERE checkout_id = ?").bind(m[1]).first();
    if (!checkout) return fail("not_found", 404);
    const order = await orderByCheckout(env, m[1]);
    return json(order ? await deliveryView(env, order) : { status: "pending" });
  }

  if (method === "POST" && path === "/api/lookup") {
    if (!(await allow(env, req, "lookup", 5, 3600))) return fail("rate_limited", 429);
    const b = await readBody(req);
    const email = normalizeEmail(b.email);
    if (!email || typeof b.orderId !== "string" || !b.orderId.trim()) return fail("missing_fields", 400);
    const order = await orderByLookup(env, email, b.orderId);
    return order ? json(await deliveryView(env, order)) : fail("not_found", 404);
  }

  if (method === "POST" && path === "/api/subscribe") {
    const b = await readBody(req);
    if (typeof b.website === "string" && b.website) return new Response(null, { status: 204 }); // honeypot
    if (!(await allow(env, req, "subscribe", 10, 3600))) return fail("rate_limited", 429);
    const email = normalizeEmail(b.email);
    if (!email) return fail("invalid_email", 400);
    const tag = isTrade(b.trade) ? `calc-${b.trade}` : b.list === "free-kit" ? "free-kit" : null;
    if (!tag) return fail("unknown_list", 400);
    const id = await enqueueKit(env, { email, add: [tag], remove: [] });
    ctx.waitUntil(processOutbox(env, [id]).catch(() => undefined));
    return new Response(null, { status: 204 });
  }

  // ---- Mock provider only: the stand-in hosted checkout and its buttons. ----
  if (path.startsWith("/api/mock/")) {
    if (env.CHECKOUT_PROVIDER !== "mock" || !env.MOCK_WEBHOOK_SECRET) return fail("not_found", 404);
    const secret = env.MOCK_WEBHOOK_SECRET;

    if (method === "GET" && (m = path.match(/^\/api\/mock\/checkout\/([A-Za-z0-9_-]{43})$/))) {
      const c = await env.DB.prepare("SELECT sku FROM checkouts WHERE checkout_id = ? AND provider = 'mock'")
        .bind(m[1]).first<{ sku: Sku }>();
      if (!c) return notFound(env, url);
      const email = normalizeEmail(url.searchParams.get("email")) ?? "";
      return new Response(mockCheckoutPage(m[1], c.sku, email), {
        headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
    }

    if (method === "POST" && (m = path.match(/^\/api\/mock\/checkout\/([A-Za-z0-9_-]{43})\/pay$/))) {
      const checkoutId = m[1];
      const c = await env.DB.prepare("SELECT sku FROM checkouts WHERE checkout_id = ? AND provider = 'mock'")
        .bind(checkoutId).first<{ sku: Sku }>();
      if (!c) return fail("not_found", 404);
      const email = normalizeEmail((await readBody(req)).email);
      if (!email) return fail("invalid_email", 400);
      const existing = await orderByCheckout(env, checkoutId);
      if (!existing) {
        const signed = await signMock(secret, { id: `evt_${randomToken(12)}`, type: "order.paid", data: {
          orderId: orderNumber(), checkoutId, sku: c.sku, email, amountCents: PRICE_CENTS[c.sku] } });
        const res = await handleWebhook(env, ctx, "mock", new Request(new URL("/api/webhook/mock", url), {
          method: "POST", headers: { [MOCK_SIG_HEADER]: signed.signature, "content-type": "application/json" }, body: signed.body }));
        if (!res.ok) return res;
      }
      return Response.redirect(new URL(`/thank-you/?checkout=${checkoutId}`, url).toString(), 303);
    }

    if (method === "POST" && path === "/api/mock/refund") {
      const b = await readBody(req);
      const order = typeof b.checkoutId === "string" ? await orderByCheckout(env, b.checkoutId) : null;
      if (!order) return fail("not_found", 404);
      const signed = await signMock(secret, { id: `evt_${randomToken(12)}`, type: "order.refunded", data: { orderId: order.order_id } });
      return handleWebhook(env, ctx, "mock", new Request(new URL("/api/webhook/mock", url), {
        method: "POST", headers: { [MOCK_SIG_HEADER]: signed.signature, "content-type": "application/json" }, body: signed.body }));
    }
  }

  return fail("not_found", 404);
}

export default {
  async fetch(req: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(req.url);
    if (url.pathname.startsWith(PRIVATE_PREFIX)) return withHeaders(await notFound(env, url), url);
    if (url.pathname.startsWith("/api/")) {
      try {
        return withHeaders(await api(req, env, ctx, url), url);
      } catch (e) {
        console.error("api error", url.pathname, e);
        return withHeaders(fail("server_error", 500), url);
      }
    }
    const m = url.pathname.match(/^\/download\/([A-Za-z0-9_-]{43})\/([a-z-]+)\/([^/]+)$/);
    if (m && req.method === "GET") {
      return withHeaders(await serveDownload(env, m[1], m[2], decodeURIComponent(m[3])), url);
    }
    if (url.pathname.startsWith("/download/")) return withHeaders(await notFound(env, url), url);
    return withHeaders(await env.ASSETS.fetch(req), url);
  },

  async scheduled(_c: ScheduledController, env: Env, ctx: ExecutionContext): Promise<void> {
    ctx.waitUntil(Promise.all([processOutbox(env), pruneRateLimits(env)]).then(() => undefined));
  },
} satisfies ExportedHandler<Env>;

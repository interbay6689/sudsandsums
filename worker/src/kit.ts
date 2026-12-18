// Kit (API v4). Every Kit action goes through the D1 outbox, so a Kit outage never fails a purchase:
// enqueue -> try now (in waitUntil) -> on failure the cron retries every 15 minutes, up to 10 attempts.
import type { Env } from "./env";

export interface KitAction {
  email: string;
  add: string[]; // tag names to add (subscriber is created if missing)
  remove: string[]; // tag names to remove
}

export const MAX_ATTEMPTS = 10;
const RETRY_MINUTES = 15;
const LEASE_MINUTES = 5;

const iso = (d: Date) => d.toISOString();
const plusMin = (m: number) => iso(new Date(Date.now() + m * 60_000));

export async function enqueueKit(env: Env, action: KitAction): Promise<number> {
  const row = await env.DB.prepare(
    "INSERT INTO kit_outbox (payload, next_try_at) VALUES (?, ?) RETURNING id",
  ).bind(JSON.stringify(action), iso(new Date())).first<{ id: number }>();
  return row!.id;
}

class KitClient {
  private tagIds?: Map<string, number>;
  constructor(private key: string, private base: string) {}

  private async call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const r = await fetch(this.base + path, {
      method,
      headers: { "X-Kit-Api-Key": this.key, "Content-Type": "application/json", Accept: "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!r.ok) throw new Error(`Kit ${method} ${path.split("?")[0]} -> ${r.status}`);
    return (r.status === 204 ? {} : await r.json()) as T;
  }

  private async tagId(name: string): Promise<number> {
    if (!this.tagIds) {
      this.tagIds = new Map();
      let after: string | null = null;
      do {
        const q: string = `/tags?per_page=1000${after ? `&after=${encodeURIComponent(after)}` : ""}`;
        const page: { tags: { id: number; name: string }[]; pagination?: { has_next_page?: boolean; end_cursor?: string } } =
          await this.call("GET", q);
        for (const t of page.tags) this.tagIds.set(t.name, t.id);
        after = page.pagination?.has_next_page ? page.pagination.end_cursor ?? null : null;
      } while (after);
    }
    let id = this.tagIds.get(name);
    if (id === undefined) {
      const created = await this.call<{ tag: { id: number } }>("POST", "/tags", { name });
      id = created.tag.id;
      this.tagIds.set(name, id);
    }
    return id;
  }

  async apply(a: KitAction): Promise<void> {
    const { subscriber } = await this.call<{ subscriber: { id: number } }>("POST", "/subscribers", { email_address: a.email });
    for (const name of a.add) {
      await this.call("POST", `/tags/${await this.tagId(name)}/subscribers`, { email_address: a.email });
    }
    for (const name of a.remove) {
      await this.call("DELETE", `/tags/${await this.tagId(name)}/subscribers/${subscriber.id}`);
    }
  }
}

/** Process due outbox rows (all, or only the given ids). Without KIT_API_KEY rows simply wait. */
export async function processOutbox(env: Env, onlyIds?: number[]): Promise<{ done: number; failed: number }> {
  if (!env.KIT_API_KEY) return { done: 0, failed: 0 };
  const client = new KitClient(env.KIT_API_KEY, env.KIT_API_BASE ?? "https://api.kit.com/v4");
  const now = iso(new Date());
  const rows = onlyIds?.length
    ? (await env.DB.prepare(`SELECT id FROM kit_outbox WHERE id IN (${onlyIds.map(() => "?").join(",")})`)
        .bind(...onlyIds).all<{ id: number }>()).results
    : (await env.DB.prepare("SELECT id FROM kit_outbox WHERE next_try_at <= ? AND attempts < ? ORDER BY id LIMIT 50")
        .bind(now, MAX_ATTEMPTS).all<{ id: number }>()).results;

  let done = 0, failed = 0;
  for (const { id } of rows) {
    // Lease the row so an overlapping run (cron + waitUntil) can't send it twice.
    const claimed = await env.DB.prepare(
      "UPDATE kit_outbox SET next_try_at = ? WHERE id = ? AND next_try_at <= ? AND attempts < ? RETURNING payload, attempts",
    ).bind(plusMin(LEASE_MINUTES), id, now, MAX_ATTEMPTS).first<{ payload: string; attempts: number }>();
    if (!claimed) continue;
    try {
      await client.apply(JSON.parse(claimed.payload) as KitAction);
      await env.DB.prepare("DELETE FROM kit_outbox WHERE id = ?").bind(id).run();
      done++;
    } catch (e) {
      failed++;
      await env.DB.prepare("UPDATE kit_outbox SET attempts = attempts + 1, next_try_at = ?, last_error = ? WHERE id = ?")
        .bind(plusMin(RETRY_MINUTES), String(e).slice(0, 300), id).run();
    }
  }
  return { done, failed };
}

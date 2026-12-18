import type { Env } from "./env";
import { sha256Hex } from "./crypto";

/** Fixed-window limit per route and client IP. The IP is hashed; the raw address is never stored. */
export async function allow(env: Env, req: Request, route: string, limit: number, windowSec: number): Promise<boolean> {
  const ip = req.headers.get("cf-connecting-ip") ?? "unknown";
  const bucket = `${route}:${(await sha256Hex(`${route}|${ip}|${env.SITE_URL}`)).slice(0, 32)}`;
  const windowStart = Math.floor(Date.now() / 1000 / windowSec) * windowSec;
  const row = await env.DB.prepare(
    `INSERT INTO rate_limits (bucket, window_start, count) VALUES (?, ?, 1)
     ON CONFLICT (bucket, window_start) DO UPDATE SET count = count + 1 RETURNING count`,
  ).bind(bucket, windowStart).first<{ count: number }>();
  return (row?.count ?? 1) <= limit;
}

export async function pruneRateLimits(env: Env): Promise<void> {
  await env.DB.prepare("DELETE FROM rate_limits WHERE window_start < ?")
    .bind(Math.floor(Date.now() / 1000) - 2 * 86400).run();
}

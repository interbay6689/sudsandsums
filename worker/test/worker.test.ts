import { SELF } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { afterEach, describe, expect, it, vi } from "vitest";
import { processOutbox, MAX_ATTEMPTS } from "../src/kit";
import { signMock, MOCK_SIG_HEADER } from "../src/providers/mock";

const BASE = "https://example.com";
let ipSeq = 0;
const ip = () => `203.0.113.${++ipSeq}`;

function post(path: string, body: unknown, headers: Record<string, string> = {}) {
  return SELF.fetch(BASE + path, {
    method: "POST", redirect: "manual",
    headers: { "content-type": "application/json", "cf-connecting-ip": ip(), ...headers },
    body: JSON.stringify(body),
  });
}

async function checkout(sku: string): Promise<string> {
  const r = await post("/api/checkout", { sku });
  expect(r.status).toBe(200);
  const { url } = (await r.json()) as { url: string };
  const id = url.match(/\/api\/mock\/checkout\/([A-Za-z0-9_-]{43})/)![1];
  return id;
}

async function pay(checkoutId: string, email = "Buyer@Example.com") {
  const r = await SELF.fetch(`${BASE}/api/mock/checkout/${checkoutId}/pay`, {
    method: "POST", redirect: "manual",
    headers: { "content-type": "application/x-www-form-urlencoded", origin: BASE },
    body: new URLSearchParams({ email }).toString(),
  });
  expect(r.status).toBe(303);
  expect(r.headers.get("location")).toBe(`${BASE}/thank-you/?checkout=${checkoutId}`);
}

type View = { status: string; orderId: string; downloadsLeft: number; files: { sku: string; name: string; version: string; url: string }[] };
async function status(checkoutId: string): Promise<View> {
  const r = await SELF.fetch(`${BASE}/api/checkout/${checkoutId}/status`);
  expect(r.status).toBe(200);
  return (await r.json()) as View;
}

async function outbox(): Promise<{ id: number; payload: string; attempts: number }[]> {
  return (await env.DB.prepare("SELECT id, payload, attempts FROM kit_outbox ORDER BY id").all<any>()).results;
}

afterEach(() => vi.restoreAllMocks());

describe("private product files", () => {
  it("are never served publicly", async () => {
    for (const p of ["/_products/manifest.json", "/_products/pressure-washing-core/0.2.0/PW-Core-v0.2.0-Excel.xlsx", "/_products/"]) {
      const r = await SELF.fetch(BASE + p);
      expect(r.status, p).toBe(404);
      expect(await r.text()).not.toContain("pw-core");
    }
  });
});

describe("checkout -> webhook -> delivery", () => {
  it("rejects unknown SKUs and foreign origins", async () => {
    expect((await post("/api/checkout", { sku: "nope" })).status).toBe(400);
    expect((await post("/api/checkout", { sku: "bundle-core" }, { origin: "https://evil.test" })).status).toBe(403);
  });

  it("is pending until the webhook, then delivers the latest version of every bundle file", async () => {
    const id = await checkout("bundle-core");
    expect((await status(id)).status).toBe("pending");
    const page = await SELF.fetch(`${BASE}/api/mock/checkout/${id}`);
    expect(await page.text()).toContain("TEST CHECKOUT");

    await pay(id);
    const v = await status(id);
    expect(v.status).toBe("paid");
    expect(v.orderId).toMatch(/^SS-[A-Z2-9]{8}$/);
    expect(v.downloadsLeft).toBe(20);
    expect(v.files.map((f) => f.name).sort()).toEqual(
      ["HC-Core-Excel.xlsx", "PW-Core-v0.2.0-Excel.xlsx", "PW-Core-v0.2.0-Google-Sheets.xlsx", "WC-Core-Excel.xlsx"]);

    const sheets = v.files.find((f) => f.name.includes("Sheets"))!;
    const dl = await SELF.fetch(BASE + sheets.url);
    expect(dl.status).toBe(200);
    expect(dl.headers.get("content-disposition")).toContain("attachment");
    expect((await dl.text()).trim()).toBe("pw-core-sheets-0.2.0");
    expect((await status(id)).downloadsLeft).toBe(19);

    const row = await env.DB.prepare("SELECT email FROM orders WHERE order_id = ?").bind(v.orderId).first<{ email: string }>();
    expect(row!.email).toBe("buyer@example.com");
    const kit = (await outbox()).map((o) => JSON.parse(o.payload));
    expect(kit).toContainEqual({ email: "buyer@example.com", add: ["buyer", "buyer-bundle-core"], remove: [] });
  });

  it("paying twice for one checkout creates one order", async () => {
    const id = await checkout("house-cleaning-core");
    await pay(id);
    await pay(id);
    const n = await env.DB.prepare("SELECT COUNT(*) AS n FROM orders WHERE checkout_id = ?").bind(id).first<{ n: number }>();
    expect(n!.n).toBe(1);
  });
});

describe("webhook", () => {
  const paid = (eventId: string, orderId: string) => ({
    id: eventId, type: "order.paid" as const,
    data: { orderId, sku: "window-cleaning-core", email: "w@example.com", amountCents: 2900 },
  });

  it("rejects a bad signature", async () => {
    const s = await signMock("wrong-secret", paid("evt_bad", "SS-BADSIG01"));
    const r = await SELF.fetch(`${BASE}/api/webhook/mock`, { method: "POST", headers: { [MOCK_SIG_HEADER]: s.signature }, body: s.body });
    expect(r.status).toBe(401);
    expect(await env.DB.prepare("SELECT 1 FROM orders WHERE order_id = 'SS-BADSIG01'").first()).toBeNull();
  });

  it("is idempotent on event id and on order id", async () => {
    const send = async (b: ReturnType<typeof paid>) => {
      const s = await signMock("test-secret", b);
      const r = await SELF.fetch(`${BASE}/api/webhook/mock`, { method: "POST", headers: { [MOCK_SIG_HEADER]: s.signature }, body: s.body });
      expect(r.status).toBe(200);
      return ((await r.json()) as { outcome: string }).outcome;
    };
    const before = (await outbox()).length;
    expect(await send(paid("evt_dup_1", "SS-DUPTEST1"))).toBe("applied");
    expect(await send(paid("evt_dup_1", "SS-DUPTEST1"))).toBe("duplicate");
    expect(await send(paid("evt_dup_2", "SS-DUPTEST1"))).toBe("ignored");
    const n = await env.DB.prepare("SELECT COUNT(*) AS n FROM orders WHERE order_id = 'SS-DUPTEST1'").first<{ n: number }>();
    expect(n!.n).toBe(1);
    expect((await outbox()).length).toBe(before + 1); // Kit tagged once
  });

  it("is not reachable for a provider that is not live", async () => {
    expect((await SELF.fetch(`${BASE}/api/webhook/polar`, { method: "POST", body: "{}" })).status).toBe(404);
  });
});

describe("refund", () => {
  it("revokes downloads and tags the buyer refunded", async () => {
    const id = await checkout("pressure-washing-core");
    await pay(id, "refund@example.com");
    const { files } = await status(id);
    const r = await post("/api/mock/refund", { checkoutId: id }, { origin: BASE });
    expect(((await r.json()) as { outcome: string }).outcome).toBe("applied");

    const v = await status(id);
    expect(v.status).toBe("refunded");
    expect(v.files).toEqual([]);
    expect((await SELF.fetch(BASE + files[0].url)).status).toBe(404);
    const kit = (await outbox()).map((o) => JSON.parse(o.payload));
    expect(kit).toContainEqual({ email: "refund@example.com", add: ["refunded"], remove: ["buyer-pressure-washing-core"] });

    const again = await post("/api/mock/refund", { checkoutId: id }, { origin: BASE });
    expect(((await again.json()) as { outcome: string }).outcome).toBe("ignored");
  });
});

describe("downloads", () => {
  it("stops at 20 downloads per token", async () => {
    const id = await checkout("house-cleaning-core");
    await pay(id);
    const v = await status(id);
    await env.DB.prepare("UPDATE orders SET downloads = 19 WHERE order_id = ?").bind(v.orderId).run();
    expect((await SELF.fetch(BASE + v.files[0].url)).status).toBe(200);
    expect((await SELF.fetch(BASE + v.files[0].url)).status).toBe(429);
  });

  it("refuses bad tokens, other SKUs, old versions and odd paths", async () => {
    const id = await checkout("pressure-washing-core");
    await pay(id);
    const { files } = await status(id);
    const token = files[0].url.split("/")[2];
    const bad = [
      `/download/${"A".repeat(43)}/pressure-washing-core/PW-Core-v0.2.0-Excel.xlsx`,
      `/download/${token}/house-cleaning-core/HC-Core-Excel.xlsx`,
      `/download/${token}/pressure-washing-core/PW-Core-v0.1.0-Excel.xlsx`,
      `/download/${token}/pressure-washing-core/..%2Fmanifest.json`,
      `/download/${token}`,
    ];
    for (const p of bad) expect((await SELF.fetch(BASE + p)).status, p).toBe(404);
  });
});

describe("order lookup", () => {
  it("needs both email and order number, and is limited to 5 tries an hour per IP", async () => {
    const id = await checkout("window-cleaning-core");
    await pay(id, "look@example.com");
    const { orderId } = await status(id);
    const me = { "cf-connecting-ip": "198.51.100.7" };
    const ok = await post("/api/lookup", { email: "LOOK@example.com", orderId: orderId.toLowerCase() }, me);
    expect(ok.status).toBe(200);
    expect(((await ok.json()) as View).files.length).toBe(1);
    expect((await post("/api/lookup", { email: "other@example.com", orderId }, me)).status).toBe(404);
    expect((await post("/api/lookup", { email: "look@example.com", orderId: "SS-NOPE0000" }, me)).status).toBe(404);
    expect((await post("/api/lookup", { email: "look@example.com" }, me)).status).toBe(400);
    expect((await post("/api/lookup", { email: "look@example.com", orderId }, me)).status).toBe(200);
    expect((await post("/api/lookup", { email: "look@example.com", orderId }, me)).status).toBe(429);
  });
});

describe("subscribe", () => {
  it("queues the calculator tag; honeypot and bad input do not", async () => {
    const before = (await outbox()).length;
    expect((await post("/api/subscribe", { email: "calc@example.com", trade: "pressure-washing" })).status).toBe(204);
    expect((await post("/api/subscribe", { email: "bot@example.com", trade: "pressure-washing", website: "x" })).status).toBe(204);
    expect((await post("/api/subscribe", { email: "calc@example.com", trade: "plumbing" })).status).toBe(400);
    expect((await post("/api/subscribe", { email: "not-an-email", trade: "house-cleaning" })).status).toBe(400);
    const rows = (await outbox()).slice(before).map((o) => JSON.parse(o.payload));
    expect(rows).toEqual([{ email: "calc@example.com", add: ["calc-pressure-washing"], remove: [] }]);
  });
});

describe("Kit outbox", () => {
  async function fresh(add: string[], remove: string[] = []) {
    await env.DB.prepare("DELETE FROM kit_outbox").run();
    await env.DB.prepare("INSERT INTO kit_outbox (payload, next_try_at) VALUES (?, ?)")
      .bind(JSON.stringify({ email: "k@example.com", add, remove }), new Date(Date.now() - 1000).toISOString()).run();
  }

  it("waits while no KIT_API_KEY is set", async () => {
    await fresh(["buyer"]);
    const spy = vi.spyOn(globalThis, "fetch");
    expect(await processOutbox(env)).toEqual({ done: 0, failed: 0 });
    expect(spy).not.toHaveBeenCalled();
    expect((await outbox()).length).toBe(1);
  });

  it("creates the subscriber, resolves or creates tags, adds and removes, then deletes the row", async () => {
    await fresh(["refunded"], ["buyer-house-cleaning-core"]);
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const u = new URL(String(input));
      const m = init?.method ?? "GET";
      calls.push(`${m} ${u.pathname}`);
      expect((init?.headers as Record<string, string>)["X-Kit-Api-Key"]).toBe("k");
      const ok = (b: unknown) => new Response(JSON.stringify(b), { status: 200 });
      if (m === "POST" && u.pathname === "/v4/subscribers") return ok({ subscriber: { id: 77 } });
      if (m === "GET" && u.pathname === "/v4/tags") return ok({ tags: [{ id: 5, name: "buyer-house-cleaning-core" }], pagination: { has_next_page: false } });
      if (m === "POST" && u.pathname === "/v4/tags") return ok({ tag: { id: 9 } });
      if (m === "POST" && u.pathname === "/v4/tags/9/subscribers") return ok({});
      if (m === "DELETE" && u.pathname === "/v4/tags/5/subscribers/77") return new Response(null, { status: 204 });
      return new Response("unexpected", { status: 500 });
    });
    expect(await processOutbox({ ...env, KIT_API_KEY: "k" })).toEqual({ done: 1, failed: 0 });
    expect(calls).toEqual(["POST /v4/subscribers", "GET /v4/tags", "POST /v4/tags", "POST /v4/tags/9/subscribers",
                           "DELETE /v4/tags/5/subscribers/77"]);
    expect(await outbox()).toEqual([]);
  });

  it("keeps a failed action for retry in 15 minutes and gives up after 10 attempts", async () => {
    await fresh(["buyer"]);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("down", { status: 503 }));
    const t0 = Date.now();
    expect(await processOutbox({ ...env, KIT_API_KEY: "k" })).toEqual({ done: 0, failed: 1 });
    const row = await env.DB.prepare("SELECT attempts, next_try_at, last_error FROM kit_outbox").first<any>();
    expect(row.attempts).toBe(1);
    expect(Date.parse(row.next_try_at) - t0).toBeGreaterThanOrEqual(14 * 60_000);
    expect(row.last_error).toContain("503");
    // Not due yet: nothing happens.
    expect(await processOutbox({ ...env, KIT_API_KEY: "k" })).toEqual({ done: 0, failed: 0 });
    // Exhausted: never retried.
    await env.DB.prepare("UPDATE kit_outbox SET attempts = ?, next_try_at = ?").bind(MAX_ATTEMPTS, new Date(0).toISOString()).run();
    expect(await processOutbox({ ...env, KIT_API_KEY: "k" })).toEqual({ done: 0, failed: 0 });
  });
});

// Test-only payment provider. The "hosted checkout" is a page on this Worker with Pay and Refund
// buttons; pressing them produces webhooks signed with MOCK_WEBHOOK_SECRET, exactly like a real
// provider would, and they go through the same verify -> store -> process path.
import { hmacHex, randomToken, safeEqual } from "../crypto";
import { isSku } from "../skus";
import type { CheckoutProvider, PaymentEvent } from "./types";

export const MOCK_SIG_HEADER = "x-mock-signature";

interface MockBody {
  id: string;
  type: "order.paid" | "order.refunded";
  data: Record<string, unknown>;
}

export async function signMock(secret: string, body: MockBody): Promise<{ body: string; signature: string }> {
  const raw = JSON.stringify(body);
  return { body: raw, signature: await hmacHex(secret, raw) };
}

export class MockProvider implements CheckoutProvider {
  readonly name = "mock";
  constructor(private siteUrl: string, private secret: string | undefined) {}

  async createCheckout(input: { sku: string; email?: string; successUrl: string }) {
    const checkoutId = randomToken();
    const url = new URL(`/api/mock/checkout/${checkoutId}`, this.siteUrl);
    if (input.email) url.searchParams.set("email", input.email);
    return { url: url.toString(), checkoutId };
  }

  async parseWebhook(req: Request): Promise<PaymentEvent | null> {
    if (!this.secret) return null;
    const raw = await req.text();
    const sig = req.headers.get(MOCK_SIG_HEADER) ?? "";
    if (!safeEqual(sig, await hmacHex(this.secret, raw))) return null;
    let b: MockBody;
    try { b = JSON.parse(raw); } catch { return null; }
    const d = b.data ?? {};
    if (b.type === "order.paid" && typeof b.id === "string" && typeof d.orderId === "string" && isSku(d.sku)
        && typeof d.email === "string" && typeof d.amountCents === "number") {
      return { type: "order.paid", eventId: b.id, orderId: d.orderId, sku: d.sku, email: d.email,
               amountCents: d.amountCents, checkoutId: typeof d.checkoutId === "string" ? d.checkoutId : undefined };
    }
    if (b.type === "order.refunded" && typeof b.id === "string" && typeof d.orderId === "string") {
      return { type: "order.refunded", eventId: b.id, orderId: d.orderId };
    }
    return null;
  }
}

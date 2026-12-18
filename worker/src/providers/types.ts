import type { Sku } from "../skus";

export type PaymentEvent =
  | { type: "order.paid"; eventId: string; orderId: string; checkoutId?: string; sku: Sku; email: string; amountCents: number }
  | { type: "order.refunded"; eventId: string; orderId: string };

export interface CheckoutProvider {
  readonly name: string;
  /** Returns a hosted checkout URL for one SKU and the provider's checkout id. */
  createCheckout(input: { sku: Sku; email?: string; successUrl: string }): Promise<{ url: string; checkoutId: string }>;
  /** Verifies the signature; returns a normalized event, or null if the request is not authentic. */
  parseWebhook(req: Request): Promise<PaymentEvent | null>;
}

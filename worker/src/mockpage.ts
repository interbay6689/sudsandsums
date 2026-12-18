// The mock provider's "hosted checkout" page. Plain HTML, clearly marked as a test.
import { PRICE_CENTS, type Sku } from "./skus";

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

export function mockCheckoutPage(checkoutId: string, sku: Sku, email: string): string {
  const price = (PRICE_CENTS[sku] / 100).toFixed(2);
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Test checkout | Suds &amp; Sums</title>
<style>body{font:16px/1.5 system-ui,sans-serif;background:#F5FAFC;color:#0F1E2E;margin:0;padding:24px}
main{max-width:440px;margin:40px auto;background:#fff;border:1px solid #D6E6EE;border-radius:12px;padding:28px}
.test{background:#FDE047;border-radius:8px;padding:10px 12px;font-weight:600;margin-bottom:18px}
label{display:block;font-weight:500;margin:16px 0 4px}input{width:100%;box-sizing:border-box;font:inherit;padding:10px 12px;border:1px solid #D6E6EE;border-radius:8px}
button{margin-top:20px;width:100%;font:inherit;font-weight:600;padding:12px;border:0;border-radius:8px;background:#0B5FA5;color:#fff;cursor:pointer}
.sum{display:flex;justify-content:space-between;font-size:1.1rem;margin-top:8px}.muted{color:#526173;font-size:.9rem}</style></head>
<body><main><div class="test">TEST CHECKOUT. No card, no real payment.</div>
<h1 style="margin:0;font-size:1.4rem">Suds &amp; Sums</h1>
<div class="sum"><span>${esc(sku)}</span><strong>$${price}</strong></div>
<form method="post" action="/api/mock/checkout/${esc(checkoutId)}/pay">
<label for="email">Email for your receipt and downloads</label>
<input id="email" name="email" type="email" required value="${esc(email)}" autocomplete="email">
<button type="submit">Pay $${price} (test)</button></form>
<p class="muted">This page stands in for the payment provider until launch. Paying sends a signed test webhook through the same code path a real payment uses.</p>
</main></body></html>`;
}

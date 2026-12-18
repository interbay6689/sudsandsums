import type { Env } from "../env";
import { MockProvider } from "./mock";
import type { CheckoutProvider } from "./types";

/** The only place that knows which payment provider is live. */
export function getProvider(env: Env): CheckoutProvider {
  switch (env.CHECKOUT_PROVIDER) {
    case "mock":
      return new MockProvider(env.SITE_URL, env.MOCK_WEBHOOK_SECRET);
    default:
      // polar / paddle are added at launch, behind the same interface.
      throw new Error(`checkout provider not configured: ${env.CHECKOUT_PROVIDER}`);
  }
}

export interface Env {
  ASSETS: Fetcher;
  DB: D1Database;
  SITE_URL: string;
  CHECKOUT_PROVIDER: string; // "mock" until launch, then "polar" | "paddle"
  PRODUCT_STORE: string; // "assets" now, "r2" once R2 is enabled
  PRODUCTS?: R2Bucket; // only with PRODUCT_STORE = "r2"
  MOCK_WEBHOOK_SECRET?: string;
  KIT_API_KEY?: string;
  KIT_API_BASE?: string; // tests point this at a mock
}

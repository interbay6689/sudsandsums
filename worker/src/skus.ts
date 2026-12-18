// SKUs are the site's product slugs. A bundle delivers the files of its component SKUs.
export const TRADES = ["pressure-washing", "house-cleaning", "window-cleaning"] as const;
export type Trade = (typeof TRADES)[number];
export type Edition = "core" | "pro";
export type SingleSku = `${Trade}-${Edition}`;
export type Sku = SingleSku | "bundle-core" | "bundle-pro";

export const PRICE_CENTS: Record<Sku, number> = {
  "pressure-washing-core": 2900, "pressure-washing-pro": 4900,
  "house-cleaning-core": 2900, "house-cleaning-pro": 4900,
  "window-cleaning-core": 2900, "window-cleaning-pro": 4900,
  "bundle-core": 6900, "bundle-pro": 11900,
};

export const SKUS = Object.keys(PRICE_CENTS) as Sku[];

export function isSku(x: unknown): x is Sku {
  return typeof x === "string" && (SKUS as string[]).includes(x);
}

export function components(sku: Sku): SingleSku[] {
  if (sku === "bundle-core") return TRADES.map((t) => `${t}-core` as SingleSku);
  if (sku === "bundle-pro") return TRADES.map((t) => `${t}-pro` as SingleSku);
  return [sku];
}

export function isTrade(x: unknown): x is Trade {
  return typeof x === "string" && (TRADES as readonly string[]).includes(x);
}

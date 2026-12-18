// Product files, by version: products/<sku>/<version>/<file>. Buyers always get the latest version.
import type { Env } from "../env";
import type { SingleSku } from "../skus";

export interface ProductFile {
  sku: SingleSku;
  version: string;
  name: string;
}

export interface ProductStore {
  /** Files of the latest version of one SKU. */
  latest(sku: SingleSku): Promise<ProductFile[]>;
  get(file: ProductFile): Promise<{ body: ReadableStream; size?: number } | null>;
}

/** Path prefix inside site/dist. The Worker refuses every public request under it. */
export const PRIVATE_PREFIX = "/_products/";

export function compareSemver(a: string, b: string): number {
  const pa = a.split(".").map(Number), pb = b.split(".").map(Number);
  for (let i = 0; i < 3; i++) if ((pa[i] ?? 0) !== (pb[i] ?? 0)) return (pa[i] ?? 0) - (pb[i] ?? 0);
  return 0;
}

type Manifest = Record<string, Record<string, string[]>>; // sku -> version -> files

/** Files deployed with the Worker's static assets, readable only through env.ASSETS from the Worker. */
export class AssetsStore implements ProductStore {
  private manifest?: Manifest;
  constructor(private assets: Fetcher) {}

  private async load(): Promise<Manifest> {
    if (!this.manifest) {
      const r = await this.assets.fetch(`https://assets.local${PRIVATE_PREFIX}manifest.json`);
      this.manifest = r.ok ? ((await r.json()) as Manifest) : {};
    }
    return this.manifest;
  }

  async latest(sku: SingleSku): Promise<ProductFile[]> {
    const versions = (await this.load())[sku] ?? {};
    const v = Object.keys(versions).sort(compareSemver).at(-1);
    return v ? versions[v].map((name) => ({ sku, version: v, name })) : [];
  }

  async get(f: ProductFile) {
    const r = await this.assets.fetch(
      `https://assets.local${PRIVATE_PREFIX}${f.sku}/${f.version}/${encodeURIComponent(f.name)}`);
    if (!r.ok || !r.body) return null;
    const len = r.headers.get("content-length");
    return { body: r.body, size: len ? Number(len) : undefined };
  }
}

/** Same layout in a private R2 bucket (products/<sku>/<version>/<file>). */
export class R2Store implements ProductStore {
  constructor(private bucket: R2Bucket) {}

  async latest(sku: SingleSku): Promise<ProductFile[]> {
    const listed = await this.bucket.list({ prefix: `products/${sku}/` });
    const byVersion = new Map<string, string[]>();
    for (const o of listed.objects) {
      const [, , version, ...rest] = o.key.split("/");
      if (!version || rest.length !== 1) continue;
      byVersion.set(version, [...(byVersion.get(version) ?? []), rest[0]]);
    }
    const v = [...byVersion.keys()].sort(compareSemver).at(-1);
    return v ? byVersion.get(v)!.sort().map((name) => ({ sku, version: v, name })) : [];
  }

  async get(f: ProductFile) {
    const o = await this.bucket.get(`products/${f.sku}/${f.version}/${f.name}`);
    return o ? { body: o.body, size: o.size } : null;
  }
}

export function getStore(env: Env): ProductStore {
  if (env.PRODUCT_STORE === "r2") {
    if (!env.PRODUCTS) throw new Error("PRODUCT_STORE=r2 but no PRODUCTS bucket binding");
    return new R2Store(env.PRODUCTS);
  }
  return new AssetsStore(env.ASSETS);
}

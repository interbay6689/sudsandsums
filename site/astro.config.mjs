import { defineConfig } from "astro/config";
import { fileURLToPath } from "node:url";

// SITE_URL decides indexing: anything on workers.dev stays noindex until the real domain is live.
const SITE_URL = process.env.SITE_URL ?? "https://www.sudsandsums.workers.dev";

export default defineConfig({
  site: SITE_URL,
  output: "static",
  trailingSlash: "always",
  build: { format: "directory" },
  vite: {
    resolve: { alias: { "@calc": fileURLToPath(new URL("../calculators/src", import.meta.url)) } },
    server: { fs: { allow: [".."] } },
  },
});

import { cloudflareTest } from "@cloudflare/vitest-plugin";
import { defineConfig } from "vitest/config";

process.env.UPDATE_SECRET ??= "test-router-secret";

export default defineConfig({
  plugins: [
    cloudflareTest({
      wrangler: { configPath: "./wrangler.jsonc" },
      miniflare: {
        bindings: {
          UPDATE_SECRET: "test-router-secret",
        },
      },
    }),
  ],
});

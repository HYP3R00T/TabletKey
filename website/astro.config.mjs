import { defineConfig } from "astro/config";

export default defineConfig({
  site: "https://tabletkey.hyperoot.dev/",
  trailingSlash: "always",
  compressHTML: true,
  devToolbar: { enabled: false },
});

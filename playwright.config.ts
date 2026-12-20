import { defineConfig } from "@playwright/test";

// Smoke tests run against the production build (`yarn build` first), served
// statically. 2D only: headless Chromium renders WWT through SwiftShader, which
// is fine for the sky view but too slow/black for a meaningful 3D check — keep
// the manual 3D checklist in README.md for that.
// Its own port, not JWST's 4173: with reuseExistingServer, a sibling app's
// preview server on the same port would silently be tested instead.
const PORT = process.env.PW_PORT ?? "4175";

export default defineConfig({
  testDir: "tests",
  timeout: 120_000,
  expect: { timeout: 60_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}/`,
    viewport: { width: 1280, height: 800 },
    launchOptions: {
      args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist"],
    },
  },
  webServer: {
    command: `node tools/serve-dist.mjs ${PORT}`,
    url: `http://127.0.0.1:${PORT}/`,
    reuseExistingServer: true,
    timeout: 30_000,
  },
});

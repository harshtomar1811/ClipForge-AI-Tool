import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'

import { defineConfig } from '@playwright/test'

// Other ports than a running ClipForge, and a data folder of its own that is thrown away.
const apiPort = 8123
const webPort = 5273
const folder = process.env.CLIPFORGE_BROWSER_TEST_DIR ?? join(tmpdir(), 'clipforge-browser-tests')
// `.\clipforge test-browser` sets this to the Python of ClipForge.
const python = process.env.CLIPFORGE_PYTHON ?? 'python'

/** Tests in real browsers, with the real backend. See backend/tests/browser/server.py. */
export default defineConfig({
  testDir: 'browser-tests',
  outputDir: join(folder, '..', 'clipforge-browser-results'),
  timeout: 90_000,
  expect: { timeout: 10_000 },
  workers: 2,
  fullyParallel: true,
  reporter: 'list',
  use: {
    baseURL: `http://127.0.0.1:${webPort}`,
    viewport: { width: 1440, height: 900 },
    locale: 'en-GB',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', use: { browserName: 'chromium' } },
    { name: 'firefox', use: { browserName: 'firefox' } },
  ],
  webServer: [
    {
      command: `"${python}" tests/browser/server.py --port ${apiPort} --web-port ${webPort} --folder "${folder}"`,
      cwd: '../backend',
      url: `http://127.0.0.1:${apiPort}/api/v1/test/samples`,
      // Draws a film, makes tiny speech models, and prepares the video.
      timeout: 300_000,
      stdout: 'ignore',
      stderr: 'pipe',
    },
    {
      command: 'npx vite',
      url: `http://127.0.0.1:${webPort}`,
      env: {
        CLIPFORGE_API_PORT: String(apiPort),
        CLIPFORGE_WEB_PORT: String(webPort),
        CLIPFORGE_VITE_CACHE: 'node_modules/.vite-browser-tests',
      },
      timeout: 60_000,
    },
  ],
})

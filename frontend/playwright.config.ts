import { defineConfig, devices } from '@playwright/test';

// E2E runs against the production build (vite preview on :4173) so the real service
// worker and manifest are tested. /api is proxied to the API (default http://localhost:8000),
// so start the backend first:  make up
const PORT = 4173;
const isCI = Boolean(process.env.CI);

// Mobile viewports from the brief (§13): 390x844 and 360x800, on Chromium and WebKit.
const mobileChromium = { ...devices['Desktop Chrome'], isMobile: true, hasTouch: true };

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  fullyParallel: true,
  // One single-process API serves every browser; two workers (CI's default) keep its latency sane.
  workers: 2,
  // Several browsers share one local API + PDF renderer: allow for a slower first response.
  // Cross-role flows (log in as teacher, then parent, then render a PDF) need more than 30 s.
  timeout: 60_000,
  expect: { timeout: 10_000 },
  forbidOnly: isCI,
  retries: isCI ? 1 : 0,
  reporter: isCI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: `http://localhost:${String(PORT)}`,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium-390', use: { ...mobileChromium, viewport: { width: 390, height: 844 } } },
    { name: 'chromium-360', use: { ...mobileChromium, viewport: { width: 360, height: 800 } } },
    { name: 'webkit-390', use: { ...devices['iPhone 13'] } },
    { name: 'webkit-360', use: { ...devices['iPhone 13'], viewport: { width: 360, height: 800 } } },
    // Laptop (PLT-03): layout checks only; the role flows above already cover behaviour.
    {
      name: 'chromium-laptop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1366, height: 768 } },
      testMatch: /(smoke|layout)\.spec\.ts/,
    },
  ],
  webServer: {
    command: 'npm run build && npm run preview',
    // The direct "wake Render" call goes to the local API instead of production.
    env: { VITE_API_WAKE_URL: '/api/v1/health?wake=1' },
    url: `http://localhost:${String(PORT)}`,
    reuseExistingServer: !isCI,
    timeout: 180_000,
  },
});

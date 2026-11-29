import { expect, test } from '@playwright/test';

interface ManifestIcon {
  src: string;
  sizes: string;
  purpose?: string;
}

interface WebManifest {
  name: string;
  display: string;
  start_url: string;
  icons: ManifestIcon[];
}

test('app shell renders and reaches the API through /api', async ({ page }) => {
  await page.goto('/');

  await expect(page.getByRole('heading', { name: 'Welcome' })).toBeVisible();
  await expect(page.getByRole('status')).toHaveText('Server connected', { timeout: 30_000 });
});

test('language toggle switches the UI to Hindi', async ({ page }) => {
  await page.goto('/');

  await page.getByRole('button', { name: 'हिंदी' }).click();

  await expect(page.getByRole('heading', { name: 'स्वागत है' })).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi');
  await expect(page.getByRole('button', { name: 'English' })).toBeVisible();
});

test('layout has no horizontal scroll at this viewport', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Welcome' })).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test('unknown routes show the not-found page', async ({ page }) => {
  await page.goto('/does-not-exist');

  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible();
});

test('web app manifest has what install prompts need', async ({ page, request }) => {
  await page.goto('/');
  const href = await page.locator('link[rel="manifest"]').getAttribute('href');
  expect(href).toBeTruthy();

  const response = await request.get(`/${(href ?? '').replace(/^\//, '')}`);
  expect(response.ok()).toBe(true);
  const manifest = (await response.json()) as WebManifest;

  expect(manifest.name).toBe('VidyaLedger');
  expect(manifest.display).toBe('standalone');
  expect(manifest.start_url).toBe('/');
  const sizes = manifest.icons.map((icon) => icon.sizes);
  expect(sizes).toEqual(expect.arrayContaining(['192x192', '512x512']));
  expect(manifest.icons.some((icon) => icon.purpose === 'maskable')).toBe(true);
});

test('Chromium reports the app as installable (PLT-01 pre-check)', async ({
  page,
  browserName,
}) => {
  test.skip(browserName !== 'chromium', 'Installability is a Chromium DevTools check');
  await page.goto('/');

  const swState = await page.evaluate(async () => {
    const registration = await navigator.serviceWorker.ready;
    return registration.active?.state ?? null;
  });
  expect(['activating', 'activated']).toContain(swState);

  const cdp = await page.context().newCDPSession(page);
  const { installabilityErrors } = await cdp.send('Page.getInstallabilityErrors');
  expect(installabilityErrors).toEqual([]);
});

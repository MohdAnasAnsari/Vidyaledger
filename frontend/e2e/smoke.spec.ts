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

test('login screen renders and reaches the API through /api', async ({ page }) => {
  await page.goto('/');

  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('heading', { name: 'VidyaLedger' })).toBeVisible();
  await expect(page.getByRole('status').first()).toHaveText('Server connected', {
    timeout: 30_000,
  });
});

test('language toggle switches the UI to Hindi', async ({ page }) => {
  await page.goto('/login');

  await page.getByRole('button', { name: 'हिंदी' }).click();

  await expect(page.getByText('स्कूल फ़ीस, हाज़िरी और सूचनाएँ')).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi');
  await expect(page.getByRole('button', { name: 'लॉग इन करें' })).toBeVisible();
});

test('layout has no horizontal scroll at this viewport', async ({ page }) => {
  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'VidyaLedger' })).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test('signed-out deep links go to the login screen', async ({ page }) => {
  await page.goto('/teachers');
  await expect(page).toHaveURL(/\/login$/);
});

test('web app manifest has what install prompts need', async ({ page, request }) => {
  await page.goto('/login');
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
  await page.goto('/login');

  const swState = await page.evaluate(async () => {
    const registration = await navigator.serviceWorker.ready;
    return registration.active?.state ?? null;
  });
  expect(['activating', 'activated']).toContain(swState);

  const cdp = await page.context().newCDPSession(page);
  const { installabilityErrors } = await cdp.send('Page.getInstallabilityErrors');
  expect(installabilityErrors).toEqual([]);
});

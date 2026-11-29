import { expect, test } from '@playwright/test';
import { login, logout } from './helpers';

// WebKit under Playwright doesn't run the service worker reliably offline; Chromium covers it.
test.skip(({ browserName }) => browserName !== 'chromium', 'service worker offline: Chromium');

test('offline: the last-loaded fees stay readable, and logout wipes them', async ({
  page,
  context,
}) => {
  await login(page, 'student');
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
  await page.getByRole('link', { name: 'Fees', exact: true }).click();
  await expect(page.getByText('Total pending')).toBeVisible();
  // The cache is written at most every 2 s.
  await expect
    .poll(() => page.evaluate(() => localStorage.getItem('vidyaledger.cache')?.includes('ledger')))
    .toBe(true);

  await context.setOffline(true);
  await page.reload();
  await expect(page.getByText(/^You're offline/)).toBeVisible();
  await expect(page.getByText('Total pending')).toBeVisible();

  await context.setOffline(false);
  await expect(page.getByText(/^You're offline/)).toHaveCount(0);
  await logout(page);
  const leftovers = await page.evaluate(() => [
    localStorage.getItem('vidyaledger.cache'),
    localStorage.getItem('vidyaledger.me'),
  ]);
  expect(leftovers.filter((v) => v !== null && !v.includes('"queries":[]'))).toEqual([]);
});

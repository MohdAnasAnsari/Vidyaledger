import { expect, test, type Page } from '@playwright/test';
import { login, type AccountKey } from './helpers';

/** PLT-03: every main screen fits the viewport (phones 360/390 px and a laptop). */
const SCREENS: Record<AccountKey, string[]> = {
  headmaster: [
    '/',
    '/fees',
    '/students',
    '/attendance',
    '/attendance/teachers',
    '/defaulters',
    '/teacher-payments',
    '/payment-claims',
    '/exports',
    '/settings',
    '/notices',
  ],
  teacher: ['/', '/attendance', '/attendance/mine', '/my-payments', '/class-fees', '/notices'],
  student: ['/', '/fees', '/attendance', '/notices', '/notifications'],
};

async function overflow(page: Page): Promise<number> {
  return page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
}

for (const [who, paths] of Object.entries(SCREENS) as [AccountKey, string[]][]) {
  test(`${who}: main screens have no horizontal scroll`, async ({ page }) => {
    test.slow(); // many screens per test
    await login(page, who);
    for (const path of paths) {
      await page.goto(path);
      await expect(page.locator('main h1').first()).toBeVisible();
      await page.waitForLoadState('networkidle');
      expect(await overflow(page), path).toBeLessThanOrEqual(0);
    }
  });
}

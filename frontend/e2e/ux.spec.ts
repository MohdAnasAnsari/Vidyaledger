import { expect, test } from '@playwright/test';
import { ACCOUNTS, login, newStudent } from './helpers';

test.describe('sleeping server', () => {
  // page.route can't see requests a service worker handles; keep it out of the way.
  test.use({ serviceWorkers: 'block' });

  test('login shows a 1:30 countdown and logs in by itself once the server answers', async ({
    page,
  }) => {
    const wakeCalls: string[] = [];
    await page.route('**/api/**', (route) => {
      // The direct call to the API's own address, which is what wakes Render.
      if (route.request().url().includes('wake=1')) wakeCalls.push(route.request().url());
      return route.abort(); // Render asleep
    });
    await page.goto('/login');
    await expect(page.getByText('Waking up the server')).toBeVisible();
    await expect(page.getByText(/^1:[0-3]\d$/)).toBeVisible();
    expect(wakeCalls.length).toBeGreaterThan(0);

    await page.getByRole('tab', { name: 'Teacher / Headmaster' }).click();
    await page.getByLabel('Mobile number').fill(ACCOUNTS.headmaster.phone);
    await page.getByLabel('Password').fill(ACCOUNTS.headmaster.secret);
    await page.getByRole('button', { name: 'Log in' }).click();
    await expect(page.getByText(/logged in automatically/)).toBeVisible();

    await page.unroute('**/api/**'); // server is up
    await expect(page.getByRole('heading', { name: /^Namaste/ })).toBeVisible({ timeout: 30_000 });
  });
});

test('back arrow returns to the previous screen, or to the parent after a reload', async ({
  page,
}) => {
  await login(page, 'headmaster');
  const back = page.getByRole('banner').getByRole('button', { name: 'Back' });
  await expect(back).toHaveCount(0); // bottom-tab screens have no back arrow

  await page.getByRole('link', { name: 'More' }).click();
  await page.getByRole('link', { name: 'Settings & school logo' }).click();
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  await back.click();
  await expect(page).toHaveURL(/\/more$/);

  await page.goto('/fees/setup'); // opened directly: nothing to go back to
  await back.click();
  await expect(page).toHaveURL(/\/fees$/);
});

test('a student opens with Details, Fees and Attendance tabs', async ({ page, request }) => {
  const student = await newStudent(request);
  await login(page, 'headmaster');
  await page.getByRole('link', { name: 'Fees', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Class-wise fees' })).toBeVisible();
  const thisMonth = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' })
    .format(new Date())
    .slice(0, 7);
  await expect(page.getByLabel('Month')).toHaveValue(thisMonth);

  await page.getByRole('searchbox').fill(student.name);
  await page.getByRole('link', { name: new RegExp(student.name) }).click();
  await expect(page).toHaveURL(/tab=fees/);
  await expect(page.getByRole('tab', { name: 'Fees' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('button', { name: 'Record payment' })).toBeVisible();

  await page.getByRole('tab', { name: 'Attendance' }).click();
  await expect(page.getByRole('button', { name: 'Download monthly report (PDF)' })).toBeVisible();
  await page.getByRole('tab', { name: 'Details' }).click();
  await expect(page.getByText("Father's mobile number")).toBeVisible();

  await page.getByRole('banner').getByRole('button', { name: 'Back' }).click();
  await expect(page).toHaveURL(/\/fees$/);
});

test('HM uploads a school logo; it shows in the header and can be removed', async ({
  page,
}, testInfo) => {
  // Changes school-wide state: run in one project only so parallel browsers don't race.
  test.skip(testInfo.project.name !== 'chromium-390', 'school-wide setting');
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==',
    'base64',
  );
  await login(page, 'headmaster');
  await page.goto('/settings#logo');
  await page.locator('#logo input[type=file]').setInputFiles({
    name: 'logo.png',
    mimeType: 'image/png',
    buffer: png,
  });
  await expect(page.getByText('Logo updated', { exact: true })).toBeVisible();
  await expect(page.getByRole('banner').locator('img')).toHaveAttribute('src', /^data:image\//);

  await page.getByRole('button', { name: 'Remove logo' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove logo' }).click();
  await expect(page.getByText('Logo removed', { exact: true })).toBeVisible();
  await expect(page.getByRole('banner').locator('img')).toHaveAttribute('src', '/logo.svg');
});

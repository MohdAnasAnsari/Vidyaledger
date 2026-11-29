import { expect, test } from '@playwright/test';
import { formatDate, todayIST } from '../src/lib/format';
import { login, logout } from './helpers';

const today = formatDate(todayIST());

test('teacher marks present on the home screen; the headmaster sees it', async ({ page }) => {
  await login(page, 'teacher');
  const present = page.getByText(/^Present · /);
  const button = page.getByRole('button', { name: 'Mark present' });
  // Check-in is once a day: an earlier run (or another browser) may have done it already.
  await expect(present.or(button)).toBeVisible();
  if (await button.isVisible()) await button.click();
  await expect(present).toBeVisible();
  await expect(button).toHaveCount(0);
  await logout(page);

  await login(page, 'headmaster');
  await page.goto('/attendance/teachers');
  await page.getByRole('button', { name: /E2E Teacher/ }).click();
  const row = page.getByRole('listitem').filter({ hasText: today }).last();
  await expect(row.getByText('Present', { exact: true })).toBeVisible();
});

test('teacher marks the register; the parent sees the day and downloads the report', async ({
  page,
}) => {
  await login(page, 'teacher');
  await page.goto('/attendance');
  await expect(page.getByRole('heading', { name: 'Mark attendance' })).toBeVisible();
  await page
    .getByRole('radiogroup', { name: 'E2E Child', exact: true })
    .getByRole('radio', { name: 'Absent' })
    .click();
  await page
    .getByRole('radiogroup', { name: 'E2E Sibling', exact: true })
    .getByRole('radio', { name: 'Leave' })
    .click();
  await page.getByRole('button', { name: 'Save attendance' }).click();
  await expect(page.getByText('Attendance saved', { exact: true })).toBeVisible();
  await expect(
    page
      .getByRole('radiogroup', { name: 'E2E Child', exact: true })
      .getByRole('radio', { name: 'Absent' }),
  ).toHaveAttribute('aria-checked', 'true');
  await logout(page);

  await login(page, 'student');
  await page.getByRole('link', { name: 'Attendance' }).click();
  await expect(page.getByRole('img', { name: `${today}: Absent` })).toBeVisible();

  const pdf = page.waitForResponse(
    (r) => r.url().includes('/report') && r.url().includes('format=pdf'),
  );
  await page.getByRole('button', { name: 'Download monthly report (PDF)' }).click();
  const response = await pdf;
  expect(response.status()).toBe(200);
  expect(response.headers()['content-type']).toContain('application/pdf');
});

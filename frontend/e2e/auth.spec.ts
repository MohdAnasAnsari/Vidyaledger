import { expect, test } from '@playwright/test';
import { ACCOUNTS, login, logout, randomMobile } from './helpers';

test('headmaster logs in, sees the role home, and logs out', async ({ page }) => {
  await login(page, 'headmaster');
  await expect(page.getByText('Headmaster', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Teachers', exact: true })).toBeVisible();
  await logout(page);
});

test('student logs in with mobile + PIN', async ({ page }) => {
  await login(page, 'student');
  await expect(page.getByText('Student / Parent', { exact: true })).toBeVisible();
});

test('wrong PIN shows a clear message', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Mobile number').fill('9000000099');
  await page.getByLabel('6-digit PIN').fill('111222');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('alert')).toContainText('Wrong mobile number or PIN/password');
});

test('HM adds a teacher who must set a new password at first login', async ({ page }) => {
  const phone = randomMobile();
  await login(page, 'headmaster');
  await page.getByRole('link', { name: 'Teachers', exact: true }).click();
  await page.getByRole('button', { name: 'Add teacher' }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Full name').fill('Playwright Teacher');
  await dialog.getByLabel('Mobile number').fill(phone);
  await dialog.getByRole('button', { name: 'Add teacher' }).click();

  const secret = (await page.getByTestId('one-time-secret').textContent())?.trim() ?? '';
  expect(secret.length).toBeGreaterThanOrEqual(8);
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(page.getByText('Playwright Teacher').first()).toBeVisible();
  await logout(page);

  await page.getByRole('tab', { name: 'Teacher / Headmaster' }).click();
  await page.getByLabel('Mobile number').fill(phone);
  await page.getByLabel('Password').fill(secret);
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('heading', { name: 'Set a new password' })).toBeVisible();
  await page.getByLabel('Current password').fill(secret);
  await page.getByLabel('New password (at least 8 characters)').fill('Fresh-pass-123');
  await page.getByLabel('Type it again').fill('Fresh-pass-123');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: 'Namaste, Playwright' })).toBeVisible();
});

test('seeded teacher sees no headmaster tools', async ({ page }) => {
  await login(page, 'teacher');
  await page.goto('/teachers');
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible();
  expect(ACCOUNTS.teacher.phone).toHaveLength(10);
});

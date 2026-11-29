import { expect, type Page } from '@playwright/test';

/** Accounts created by backend/scripts/seed_e2e.py. */
export const ACCOUNTS = {
  headmaster: { phone: '9000000001', secret: 'E2e-Head-pass1', name: 'E2E Headmaster' },
  teacher: { phone: '9000000002', secret: 'E2e-Teach-pass1', name: 'E2E Teacher' },
  student: { phone: '9000000003', secret: '246810', name: 'E2E Parent' },
} as const;

export type AccountKey = keyof typeof ACCOUNTS;

export async function login(page: Page, who: AccountKey): Promise<void> {
  const account = ACCOUNTS[who];
  await page.goto('/login');
  await page
    .getByRole('tab', { name: who === 'student' ? 'Student / Parent' : 'Teacher / Headmaster' })
    .click();
  await page.getByLabel('Mobile number').fill(account.phone);
  await page.getByLabel(who === 'student' ? '6-digit PIN' : 'Password').fill(account.secret);
  await page.getByRole('button', { name: 'Log in' }).click();
  // argon2 verification is deliberately slow; with four browsers on one local API it can take
  // several seconds, so the first screen after login gets a longer wait.
  const afterLogin = { timeout: 20_000 };
  if (who === 'student') {
    // The seeded parent has two children (siblings): pick the first.
    await expect(page.getByRole('heading', { name: 'Choose your child' })).toBeVisible(afterLogin);
    await page.getByRole('button', { name: /E2E Child/ }).click();
  }
  await expect(page.getByRole('heading', { name: /^Namaste/ })).toBeVisible(afterLogin);
}

export const E2E_INTAKE_SECRET = 'e2e-intake-secret-0123456789';

export async function logout(page: Page): Promise<void> {
  await page.getByRole('link', { name: 'More' }).click();
  await page.getByRole('button', { name: 'Log out' }).click();
  await expect(page.getByRole('button', { name: 'Log in' })).toBeVisible();
}

export function randomMobile(): string {
  return `9${String(Math.floor(100_000_000 + Math.random() * 899_999_999))}`;
}

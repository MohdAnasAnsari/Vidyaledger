import { expect, type APIRequestContext, type Page } from '@playwright/test';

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

export async function hmToken(request: APIRequestContext): Promise<string> {
  const response = await request.post('/api/v1/auth/login', {
    data: { kind: 'staff', phone: ACCOUNTS.headmaster.phone, secret: ACCOUNTS.headmaster.secret },
  });
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { access_token: string }).access_token;
}

/** A fresh student in 6-A taking Mathematics + English (₹500/month), created via the API. */
export async function newStudent(request: APIRequestContext) {
  const token = await hmToken(request);
  const auth = { Authorization: `Bearer ${token}` };
  const classes = (await (await request.get('/api/v1/classes', { headers: auth })).json()) as {
    id: string;
    label: string;
    subjects: { id: string; code: string }[];
  }[];
  const sixA = classes.find((c) => c.label === '6-A');
  if (!sixA) throw new Error('seed missing class 6-A');
  const phone = randomMobile();
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
  const response = await request.post('/api/v1/students', {
    headers: auth,
    data: {
      full_name: `Fee Kid ${phone.slice(-4)}`,
      father_name: 'Payer Parent',
      father_phone: phone,
      class_id: sixA.id,
      subject_ids: sixA.subjects.filter((s) => s.code !== 'SCI').map((s) => s.id),
      join_date: `${today.slice(0, 7)}-01`,
      consent_confirmed: true,
    },
  });
  expect(response.status()).toBe(201);
  const body = (await response.json()) as {
    student: { id: string; full_name: string };
    one_time_pin: string;
  };
  return { id: body.student.id, name: body.student.full_name, phone, pin: body.one_time_pin };
}

export async function parentLogin(page: Page, phone: string, pin: string): Promise<void> {
  await page.getByLabel('Mobile number').fill(phone);
  await page.getByLabel('6-digit PIN').fill(pin);
  await page.getByRole('button', { name: 'Log in' }).click();
  await page.getByLabel('Current PIN').fill(pin);
  await page.getByLabel('New 6-digit PIN').fill('864213');
  await page.getByLabel('Type it again').fill('864213');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: /^Namaste/ })).toBeVisible();
}

import { createHmac } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { E2E_INTAKE_SECRET, login, logout, randomMobile } from './helpers';

function today(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
}

async function parentFirstLogin(page: Page, phone: string, pin: string): Promise<void> {
  await page.getByLabel('Mobile number').fill(phone);
  await page.getByLabel('6-digit PIN').fill(pin);
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('heading', { name: 'Set a new PIN' })).toBeVisible();
  await page.getByLabel('Current PIN').fill(pin);
  await page.getByLabel('New 6-digit PIN').fill('753159');
  await page.getByLabel('Type it again').fill('753159');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: /^Namaste/ })).toBeVisible();
}

test('sibling login shows the child picker and the chosen child', async ({ page }) => {
  await login(page, 'student');
  await expect(page.getByText('E2E Child', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Switch child' }).click();
  await page.getByRole('button', { name: /E2E Sibling/ }).click();
  await expect(page.getByText('E2E Sibling', { exact: true })).toBeVisible();
});

test('teacher adds a student in the app; the parent logs in with the one-time PIN', async ({
  page,
}) => {
  const phone = randomMobile();
  const name = `Kavya ${phone.slice(-4)}`;
  await login(page, 'teacher');
  await page.goto('/students/new');
  await page.getByLabel("Student's full name").fill(name);
  await page.getByLabel("Father's name").fill('Suresh Verma');
  await page.getByLabel("Father's mobile number").fill(phone);
  await page.getByLabel('Class', { exact: true }).selectOption({ label: '6-A' });
  await page.getByLabel('Mathematics').check();
  await page.getByLabel(/The parent agreed/).check();
  await page.getByRole('button', { name: 'Save student' }).click();

  const pin = (await page.getByTestId('one-time-secret').textContent())?.trim() ?? '';
  expect(pin).toMatch(/^\d{6}$/);
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(page.getByRole('heading', { name })).toBeVisible();
  await expect(page.getByRole('main').getByText('E2E Teacher')).toBeVisible(); // "Added by"
  await logout(page);

  await parentFirstLogin(page, phone, pin);
  await expect(page.getByText(name, { exact: true })).toBeVisible();
});

test('Google Form submission → review → approve → parent can log in', async ({ page, request }) => {
  const phone = randomMobile();
  const name = `Ishaan ${phone.slice(-4)}`;
  const body = JSON.stringify({
    external_id: `e2e-${phone}`,
    submitted_at: new Date().toISOString(),
    fields: {
      student_name: name,
      father_name: 'Mahesh Gupta',
      father_phone: phone,
      student_phone: '',
      class: 'Class VI-A',
      subjects: ['Mathematics', 'English'],
      join_date: today(),
      address: '',
      dob: '',
      consent: ['I agree'],
    },
  });
  const timestamp = String(Math.floor(Date.now() / 1000));
  const signature = createHmac('sha256', E2E_INTAKE_SECRET)
    .update(`${timestamp}.${body}`)
    .digest('hex');
  const response = await request.post('/api/v1/intake/google-form/E2E', {
    data: body,
    headers: {
      'Content-Type': 'application/json',
      'X-Timestamp': timestamp,
      'X-Signature': signature,
    },
  });
  expect(response.status()).toBe(201);

  await login(page, 'teacher');
  await page.goto('/intake');
  await page.getByText(name).click();
  await expect(page.getByLabel("Student's full name")).toHaveValue(name);
  await expect(page.getByLabel('Class', { exact: true })).toHaveValue(/.+/);
  await page.getByRole('button', { name: 'Approve & create student' }).click();
  const pin = (await page.getByTestId('one-time-secret').textContent())?.trim() ?? '';
  expect(pin).toMatch(/^\d{6}$/);
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(page.getByRole('heading', { name })).toBeVisible();
  await expect(page.getByText('via Google Form')).toBeVisible();
  await logout(page);

  await parentFirstLogin(page, phone, pin);
  await expect(page.getByText(name, { exact: true })).toBeVisible();
});

test('headmaster sees classes with their subjects', async ({ page }) => {
  await login(page, 'headmaster');
  await page.goto('/academics');
  await expect(page.getByText('6-A', { exact: true })).toBeVisible();
  await expect(page.getByText(/Mathematics/).first()).toBeVisible();
});

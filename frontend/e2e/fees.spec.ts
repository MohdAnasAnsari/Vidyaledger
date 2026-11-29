import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { ACCOUNTS, login, logout, randomMobile } from './helpers';

async function hmToken(request: APIRequestContext): Promise<string> {
  const response = await request.post('/api/v1/auth/login', {
    data: { kind: 'staff', phone: ACCOUNTS.headmaster.phone, secret: ACCOUNTS.headmaster.secret },
  });
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { access_token: string }).access_token;
}

/** A fresh student in 6-A taking Mathematics + English (₹500/month), created via the API. */
async function newStudent(request: APIRequestContext) {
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

async function parentLogin(page: Page, phone: string, pin: string): Promise<void> {
  await page.getByLabel('Mobile number').fill(phone);
  await page.getByLabel('6-digit PIN').fill(pin);
  await page.getByRole('button', { name: 'Log in' }).click();
  await page.getByLabel('Current PIN').fill(pin);
  await page.getByLabel('New 6-digit PIN').fill('864213');
  await page.getByLabel('Type it again').fill('864213');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: /^Namaste/ })).toBeVisible();
}

test('HM records a cash payment; the parent sees the invoice and can open it', async ({
  page,
  request,
}) => {
  const student = await newStudent(request);

  await login(page, 'headmaster');
  await page.goto(`/students/${student.id}/fees`);
  await expect(page.getByText('₹500.00').first()).toBeVisible();
  await page.getByRole('button', { name: 'Record payment' }).click();
  await page.getByLabel('Amount received (₹)').fill('500');
  await page.getByRole('button', { name: 'Next' }).click();
  await expect(page.getByText(`Record ₹500.00 received from ${student.name}?`)).toBeVisible();
  await page.getByRole('button', { name: 'Record payment' }).click();
  await expect(page.getByRole('heading', { name: 'Payment recorded' })).toBeVisible();
  const invoiceNo = (await page.getByText(/^E2E\/\d{4}-\d{2}\/\d{6}$/).textContent())?.trim() ?? '';
  expect(invoiceNo).toMatch(/^E2E\//);
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(page.getByText('Paid', { exact: true }).first()).toBeVisible();
  await logout(page);

  await parentLogin(page, student.phone, student.pin);
  await page.getByRole('link', { name: 'Fees' }).click();
  await page.getByRole('tab', { name: 'Payments & invoices' }).click();
  await expect(page.getByText(invoiceNo, { exact: false })).toBeVisible();

  // Headless browsers download PDFs instead of showing them, so catch the signed URL request.
  const signedRequest = page
    .context()
    .waitForEvent('request', (r) => r.url().includes('X-Amz-Signature'));
  await page.getByRole('button', { name: 'View invoice' }).click();
  const url = (await signedRequest).url();
  expect(url).toContain('X-Amz-Expires=300');
  const pdf = await request.get(url);
  expect(pdf.status()).toBe(200);
  expect((await pdf.body()).subarray(0, 4).toString()).toBe('%PDF');
});

test('fee setup shows the class fees', async ({ page }) => {
  await login(page, 'headmaster');
  await page.goto('/fees/setup');
  await expect(page.getByText('Mathematics', { exact: true })).toBeVisible();
  await expect(page.getByText('₹300.00')).toBeVisible();
  await expect(page.getByText('₹900.00')).toBeVisible(); // all three subjects per month
});

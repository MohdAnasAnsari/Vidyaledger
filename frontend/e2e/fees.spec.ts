import { expect, test } from '@playwright/test';
import { login, logout, newStudent, parentLogin } from './helpers';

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

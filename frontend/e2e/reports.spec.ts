import { expect, test } from '@playwright/test';
import { login, logout, newStudent, parentLogin } from './helpers';

test('HM records a teacher payment; the teacher sees it in My payments', async ({ page }) => {
  const rupees = String(1000 + Math.floor(Math.random() * 8999));
  const shown = `₹${rupees.slice(0, 1)},${rupees.slice(1)}.00`;
  await login(page, 'headmaster');
  await page.goto('/teacher-payments');
  await page.getByRole('button', { name: 'Record payment' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Teacher').selectOption({ label: 'E2E Teacher' });
  await dialog.getByLabel('Amount (₹)').fill(rupees);
  await dialog.getByRole('button', { name: 'Next' }).click();
  await expect(page.getByText(`Pay ${shown} to E2E Teacher`)).toBeVisible();
  await page.getByRole('dialog').getByRole('button', { name: 'Record payment' }).click();
  await expect(page.getByText('Payment recorded', { exact: true })).toBeVisible();
  await logout(page);

  await login(page, 'teacher');
  await page.goto('/my-payments');
  await expect(page.getByRole('heading', { name: 'My payments' })).toBeVisible();
  await expect(page.getByText(shown).first()).toBeVisible();
});

test('HM dashboard, class fee view and defaulters load', async ({ page }) => {
  await login(page, 'headmaster');
  await expect(page.getByText(/^Fees for .*: collected$/)).toBeVisible();
  await expect(page.getByText('Defaulters', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Fees', exact: true }).click();
  await expect(page.getByRole('group', { name: 'Filter by status' })).toBeVisible();
  await expect(page.getByText('E2E Child').first()).toBeVisible();
  await page.getByRole('button', { name: /^Due · \d+$/ }).click();
  await expect(page.getByRole('button', { name: /^Due · \d+$/ })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await page.goto('/defaulters');
  await expect(page.getByRole('heading', { name: 'Defaulters' })).toBeVisible();
  await expect(page.getByText(/students? owes?/)).toBeVisible();
});

test('family pays by UPI and says so; the HM approves it into a payment', async ({
  page,
  request,
}) => {
  const kid = await newStudent(request);
  const utr = `9${String(Date.now()).slice(-11)}`;
  await page.goto('/login');
  await parentLogin(page, kid.phone, kid.pin);
  await page.getByRole('link', { name: 'Fees' }).click();
  const payLink = page.getByRole('link', { name: /^Pay ₹500\.00 in a UPI app$/ });
  await expect(payLink).toBeVisible();
  expect(await payLink.getAttribute('href')).toMatch(
    /^upi:\/\/pay\?pa=e2e%40upi&.*am=500\.00&cu=INR/,
  );
  await page.getByRole('button', { name: 'I have paid' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('UPI reference (UTR)').fill(utr);
  await dialog.getByRole('button', { name: 'Send to school' }).click();
  await expect(page.getByText(`Ref ${utr}`)).toBeVisible();
  await expect(page.getByText('Waiting', { exact: true })).toBeVisible();
  await logout(page);

  await login(page, 'headmaster');
  await page.goto('/payment-claims');
  const claim = page.getByRole('listitem').filter({ hasText: utr });
  await expect(claim).toBeVisible();
  await claim.getByRole('button', { name: 'Approve' }).click();
  await expect(page.getByText(new RegExp(`Record ₹500\\.00 for ${kid.name}`))).toBeVisible();
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();
  await expect(page.getByText('Payment recorded', { exact: true })).toBeVisible();
  await expect(claim).toHaveCount(0); // gone from the pending list
});

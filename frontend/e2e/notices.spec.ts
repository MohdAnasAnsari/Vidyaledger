import { expect, test } from '@playwright/test';
import { login, logout } from './helpers';

const PDF = Buffer.from('%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n');

test('teacher posts a notice with a PDF; the parent gets it in the inbox and opens the file', async ({
  page,
}) => {
  const title = `PTM ${String(Date.now()).slice(-6)}`;
  await login(page, 'teacher');
  await page.goto('/notices/new');
  await page.getByLabel('Type').selectOption('NOTICE');
  await page.getByLabel('Title').fill(title);
  await page.getByLabel('Details').fill('Parent-teacher meeting on Saturday, 10 am.');
  await page.getByLabel('6-A').check();
  await page.getByLabel('Attach a file (optional)').setInputFiles({
    name: 'ptm.pdf',
    mimeType: 'application/pdf',
    buffer: PDF,
  });
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await expect(page.getByText(/Read by 0 of \d+/)).toBeVisible();
  await logout(page);

  await login(page, 'student');
  await page.getByRole('link', { name: /Notifications, \d+ unread/ }).click();
  await expect(page.getByText(`Notice: ${title}`)).toBeVisible();
  await page.getByText(`Notice: ${title}`).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await expect(page.getByText('ptm.pdf')).toBeVisible();

  const signed = page.context().waitForEvent('request', (r) => r.url().includes('X-Amz-Signature'));
  await page.getByRole('button', { name: 'Open file' }).click();
  expect((await signed).url()).toContain('X-Amz-Expires=300');

  await page.goto('/notices');
  await expect(page.getByText(title)).toBeVisible();
});

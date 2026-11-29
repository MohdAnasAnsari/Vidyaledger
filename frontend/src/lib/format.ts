/** Display helpers: ₹ with Indian grouping, DD MMM YYYY dates, IST everywhere (brief §11). */

const inr = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** 12345600 paise -> "₹1,23,456.00". */
export function formatINR(paise: number): string {
  return inr.format(paise / 100);
}

/** "1,234.50" / "1234.5" (rupees typed by a person) -> 123450 paise, or null if invalid. */
export function parseRupeesToPaise(input: string): number | null {
  const cleaned = input.replace(/[,\s₹]/g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null;
  const [whole = '0', fraction = ''] = cleaned.split('.');
  return Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
}

const dateFmt = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});
const dateTimeFmt = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Asia/Kolkata',
});
const monthFmt = new Intl.DateTimeFormat('en-GB', {
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});

function dateOnly(value: string): Date {
  const [y = '1970', m = '1', d = '1'] = value.slice(0, 10).split('-');
  return new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
}

/** "2026-04-05" -> "05 Apr 2026". */
export function formatDate(value: string | null | undefined): string {
  return value ? dateFmt.format(dateOnly(value)) : '—';
}

/** ISO timestamp -> "05 Apr 2026, 14:30" in IST. */
export function formatDateTime(value: string | null | undefined): string {
  return value ? dateTimeFmt.format(new Date(value)) : '—';
}

/** "2026-04-01" or "2026-04" -> "Apr 2026". */
export function formatMonth(value: string): string {
  return monthFmt.format(dateOnly(value.length === 7 ? `${value}-01` : value));
}

/** Today's date in IST as YYYY-MM-DD. */
export function todayIST(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
}

/** Current month in IST as YYYY-MM. */
export function currentMonthIST(): string {
  return todayIST().slice(0, 7);
}

export function maskPhone(phone: string): string {
  return phone.length === 10 ? `${phone.slice(0, 2)}xxxxxx${phone.slice(8)}` : phone;
}

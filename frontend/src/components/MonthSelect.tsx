import { currentMonthIST, formatMonth } from '../lib/format';
import { Select } from './ui';

function shift(month: string, delta: number): string {
  const [y = 2026, m = 1] = month.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1 + delta, 1)).toISOString().slice(0, 7);
}

/** The current month and the `count - 1` before it, newest first: "Nov 2026", … */
export function MonthSelect({
  id,
  value,
  onChange,
  count = 18,
  ariaLabel,
}: {
  id?: string;
  value: string;
  onChange: (month: string) => void;
  count?: number;
  ariaLabel?: string;
}) {
  const current = currentMonthIST();
  const months = Array.from({ length: count }, (_, i) => shift(current, -i));
  if (!months.includes(value)) months.push(value);
  return (
    <Select id={id} aria-label={ariaLabel} value={value} onChange={(e) => onChange(e.target.value)}>
      {months.map((m) => (
        <option key={m} value={m}>
          {formatMonth(m)}
        </option>
      ))}
    </Select>
  );
}

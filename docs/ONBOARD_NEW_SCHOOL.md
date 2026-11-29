# Onboarding a new school

Done by the platform admin (the developer) from a terminal. There is no UI for this, by design (brief §1).

## 1. Create the school and its first Headmaster

Local:

```bash
docker compose run --rm api python scripts/create_school.py \
  --name "Demo Public School" --code DPS --prefix DPS \
  --address "Main Road, Lucknow" --phone "0522-1234567" \
  --hm-name "Asha Verma" --hm-phone 9876543210
```

Production: run the same script from your computer with the production database URL and secrets
(Render's Shell tab needs a paid plan). The exact command is in
[DEPLOYMENT.md §3.5](DEPLOYMENT.md#35-first-school-and-first-login).

| Flag | Required | Meaning |
|---|---|---|
| `--name` | yes | School name as printed on invoices |
| `--code` | yes | Short unique code, e.g. `DPS`. Used in the Google Form webhook URL |
| `--prefix` | no | Invoice prefix (2–10 A–Z/0–9). Default: the code. Invoices look like `DPS/2026-27/000001` |
| `--address`, `--phone`, `--upi-vpa` | no | Printed on invoices. The UPI VPA powers the optional "Pay via UPI" button |
| `--session-start-month` | no | Default 4 (April) |
| `--hm-name`, `--hm-phone` | yes | First Headmaster |
| `--hm-password` | no | Generated if omitted |

The script creates the school, default settings, feature flags (all on except "Pay via UPI"), the
current academic session and the Headmaster. It prints:

- the Headmaster's **one-time password**, shown once. They must change it at first login.
- the school's **Google Form intake secret**, used in the Apps Script (M2).

Running it again with the same code is refused (exit code 1).

## 2. Hand over

Give the Headmaster the app URL, their mobile number and the one-time password. On first login the app
makes them choose a new password.

## 3. Headmaster setup (in the app)

1. **More → Settings**: address, phone, invoice prefix, UPI VPA, weekly off days, attendance edit windows.
2. **More → Settings → Features**: switch off what the school won't use.
3. **More → Teachers**: add teachers. Each gets a one-time password.
4. Classes, subjects and the fee structure (M2/M3), then students or the Google Form (M2).
5. **Optional: "Pay via UPI"** (M6). Set the school's UPI ID in **Settings**, then switch on
   **UPI pay link** under **Features**. Families then see a pay button (QR code on a computer) and
   "I have paid". Check each claim in **More → UPI payment claims** against the bank/UPI statement
   before approving it. Approval issues a normal invoice.

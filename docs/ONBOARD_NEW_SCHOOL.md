# Onboarding a new school

> Arrives in **M1** with `backend/scripts/create_school.py` (brief §4). That script is the PLATFORM_ADMIN
> CLI that creates a school, its default settings and feature flags, and the first Headmaster account.

Outline of what this guide will cover:

1. Run `create_school.py` with the school name, code, Headmaster name and phone.
2. Hand the Headmaster the one-time password. They must change it on first login.
3. Headmaster fills in school settings (address, logo, receipt prefix, UPI VPA, session start month).
4. Headmaster turns feature flags on or off (`attendance_students`, `attendance_teachers`, `notices`,
   `payroll`, `upi_pay_link`, `google_form_intake`).
5. Headmaster sets up classes, subjects, teachers and the fee structure.
6. Optional: the Google Form intake (`integrations/google-apps-script/Code.gs`, M2).

# Testing checklist

This file mirrors the owner's tracker (`Fees_App_Test_Tracker.xlsx`, sheet *Tracker*): **83 cases** with
IDs AUTH, INT, FEE, PAY, INV, ATT, TAT, NOT, PAYT, SEC, PLT, PERF and OPS. The rows below were generated
from that spreadsheet, so the wording matches it exactly.

- **Coverage** names the automated test (`file › test name`) that proves the row, or says *Manual*.
  `—` means the row's milestone hasn't been built yet.
- **Status** uses the tracker's values: Not started, In progress, Pass, Fail, Blocked, Retest.
  Rows are updated when their milestone is delivered. The owner's spreadsheet stays the source of truth
  for manual results (tester, date, bug link).
- The tracker uses `PAYT-` for teacher payments. Brief §13 calls it `PAY-T-`. This file follows the
  tracker (DECISIONS D-018).

## Milestone status

| Milestone | Rows | Delivered |
|---|---|---|
| M0 Scaffold | PLT-01 | ✅ 2026-11-29. PLT-01 needs the owner's phone test (see DEPLOYMENT.md › "Install the PWA on an Android phone") |
| M1 Core / auth | AUTH-01..03, 05..10, SEC-02, SEC-03 | ✅ 2026-11-29 (AUTH-08/09 finish with the M3 endpoints) |
| M2 Academics + intake | AUTH-04, AUTH-11, INT-01..09 | ✅ 2026-11-29 (INT-01 still needs one real Google Form test by the owner) |
| M3 Fees / payments / invoices | FEE-*, PAY-*, INV-01..06, OPS-03 | ✅ 2026-11-29 (manual: INV-02 visual Hindi check, INV-03, INV-04 on real devices) |
| M4 Notifications + notices | NOT-*, PLT-02 | ✅ 2026-11-29 (manual: NOT-05/06 push on real phones with VAPID keys, PLT-02) |
| M5 Attendance | ATT-*, TAT-* | ✅ 2026-11-29 (manual: ATT-01 on a real phone, ATT-06 PDF on a real phone) |
| M6 Payroll, reports, UPI | PAYT-*, INV-07 | ✅ 2026-11-29 (manual: INV-07 UPI app on a real Android/iPhone) |
| M7 Hardening + deploy | SEC-01, SEC-04, SEC-05, PLT-03..05, PERF-*, OPS-01, OPS-02, OPS-04 | ✅ 2026-11-29 for everything that can run without the owner's accounts and phones. Owner: OPS-04 deploy, OPS-01 secrets, PERF-01 on Android, SEC-05 log check |

## Automated tests that don't map to a tracker row (M0)

| Test | What it proves |
|---|---|
| `backend/tests/test_health.py` | Liveness needs no DB. Readiness returns 200 with the DB up and 503 when it is unreachable |
| `backend/tests/test_config.py` | Supabase-style DB URLs are normalised. Direct URL is used for migrations, falls back when blank. CORS env parsing. OpenAPI docs are off in production |
| `frontend/e2e/smoke.spec.ts` | Shell renders and reaches the API through `/api`. Hindi toggle. Not-found route. Manifest shape. All on Chromium + WebKit at 390×844 and 360×800 |

## Cases

### Auth & roles

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| AUTH-01 | M1 | Student login with mobile + 6-digit PIN | Logs in; wrong PIN rejected with clear message | P0 | Auto | All | `backend/tests/test_auth.py` › *test_student_logs_in_with_mobile_and_pin*, *test_wrong_pin_is_rejected_with_clear_message*; `frontend/e2e/auth.spec.ts` › *student logs in with mobile + PIN*, *wrong PIN shows a clear message* | Pass |
| AUTH-02 | M1 | First login forces PIN/password change | Cannot use app until secret changed | P0 | Auto | All | `test_auth.py` › *test_first_login_forces_secret_change*, *test_student_new_pin_rules*; `auth.spec.ts` › *HM adds a teacher who must set a new password at first login* | Pass |
| AUTH-03 | M1 | 5 wrong attempts on same phone | Account locked 15 min; correct secret also refused during lock | P0 | Auto | API | `test_auth.py` › *test_five_wrong_attempts_lock_the_phone_for_15_minutes*, *test_successful_login_resets_failure_count*, *test_auth_endpoints_are_rate_limited_per_ip* | Pass |
| AUTH-04 | M2 | Two siblings share one father mobile | After login a student picker shows both; data switches correctly | P0 | Auto+Manual | All | `test_students.py` › *test_siblings_share_one_login_and_switch*; `e2e/students.spec.ts` › *sibling login shows the child picker and the chosen child* | Pass |
| AUTH-05 | M1 | Teacher/HM password login | Logs in; role-specific home screen | P0 | Auto | All | `test_auth.py` › *test_teacher_and_headmaster_log_in_with_password*; `auth.spec.ts` › *headmaster logs in, sees the role home, and logs out*, *seeded teacher sees no headmaster tools* | Pass |
| AUTH-06 | M1 | Access token expiry + refresh | Session continues silently; reused refresh token revokes session | P1 | Auto | API | `test_auth.py` › *test_expired_access_token_is_rejected*, *test_refresh_rotates_the_token_and_session_continues*, *test_reused_refresh_token_revokes_the_whole_family* | Pass |
| AUTH-07 | M1 | HM deactivates a teacher | Teacher's next request returns 401; cannot log in | P0 | Auto | API | `test_auth.py` › *test_deactivated_teacher_is_locked_out_immediately* | Pass |
| AUTH-08 | M1 | Student calls another student's dues API by changing ID | 404; no data leaked (IDOR) | P0 | Auto | API | `backend/tests/test_fees.py` › *test_student_cannot_read_another_students_dues* (dues + payments), `backend/tests/test_invoices.py` › *test_signed_link_is_short_lived_and_scoped* | Pass |
| AUTH-09 | M1 | Teacher calls record-payment API directly | 403 | P0 | Auto | API | `backend/tests/test_payments.py` › *test_teacher_cannot_record_or_void_payments*; `test_rbac.py` rows for payments | Pass |
| AUTH-10 | M1 | User of school X requests a school Y record | 404 | P0 | Auto | API | `test_tenancy.py` (all 5 tests), `test_teachers.py` › *test_other_school_teacher_is_invisible*, `test_school_config.py` › *test_sessions_are_per_school*, `test_audit_and_errors.py` › *test_audit_viewer_is_scoped_to_the_school* | Pass |
| AUTH-11 | M2 | Teacher/HM resets a student PIN | New one-time PIN works; old PIN fails; audit row created | P1 | Auto | All | `test_students.py` › *test_reset_pin* | Pass |

### Google Form intake

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| INT-01 | M2 | Submit Google Form with valid data | Entry appears in pending queue with all fields | P0 | Manual | All | API side automated: `test_intake.py` › *test_valid_submission_lands_in_the_pending_queue*; `e2e/students.spec.ts` › *Google Form submission → review → approve*. Manual: one real Google Form submission (DEPLOYMENT.md §4) | In progress |
| INT-02 | M2 | Webhook with wrong HMAC signature | 401; nothing stored | P0 | Auto | API | `test_intake.py` › *test_wrong_signature_is_rejected_and_nothing_stored* | Pass |
| INT-03 | M2 | Webhook with timestamp older than 5 min | 401 (replay blocked) | P1 | Auto | API | `test_intake.py` › *test_stale_timestamp_is_rejected* | Pass |
| INT-04 | M2 | Same form response delivered twice | Only one submission row | P0 | Auto | API | `test_intake.py` › *test_same_response_twice_creates_one_row* | Pass |
| INT-05 | M2 | Same name+father+class already exists | Flagged as possible duplicate; still reviewable | P1 | Auto | API | `test_intake.py` › *test_existing_child_is_flagged_as_possible_duplicate* | Pass |
| INT-06 | M2 | Invalid mobile / unknown class or subject | Kept as pending with validation errors shown; not dropped | P1 | Auto | API | `test_intake.py` › *test_invalid_mobile_and_unknown_class_are_kept_with_errors* | Pass |
| INT-07 | M2 | Teacher approves a submission | Student ACTIVE, subjects saved, roll no set, one-time PIN shown, 'Added by' = teacher | P0 | Auto+Manual | All | `test_intake.py` › *test_teacher_approves_a_submission*; `e2e/students.spec.ts` › *Google Form submission → review → approve → parent can log in* | Pass |
| INT-08 | M2 | Teacher adds student directly in app | Source = APP; teacher name shown in 'Added by' column and filter | P0 | Auto+Manual | All | `test_students.py` › *test_teacher_adds_student_in_app_and_parent_logs_in*; `e2e/students.spec.ts` › *teacher adds a student in the app* | Pass |
| INT-09 | M2 | Consent checkbox unticked | Submission rejected / flagged; consent time stored when ticked | P1 | Auto | API | `test_intake.py` › *test_unticked_consent_is_flagged_and_blocks_approval_until_confirmed* | Pass |

### Fee calculation

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| FEE-01 | M3 | HM adds subject fees for class 6 (Math 300, Eng 200, Sci 400) | Saved; visible on Fee Setup page | P0 | Manual | All | `backend/tests/test_fees.py` › *test_hm_sets_up_subject_fees*; `e2e/fees.spec.ts` › *fee setup shows the class fees* | Pass |
| FEE-02 | M3 | Student with Math only / Math+Eng / Math+Eng+Sci | Monthly due = 300 / 500 / 900 | P0 | Auto | API | `backend/tests/test_fees.py` › *test_monthly_fee_depends_on_subjects* | Pass |
| FEE-03 | M3 | Class-wide item + subject items together | Due = class item + taken subjects only | P0 | Auto | API | `backend/tests/test_fees.py` › *test_class_wide_item_plus_taken_subjects* | Pass |
| FEE-04 | M3 | HM changes a fee from next month | Old months unchanged; new amount from effective month | P0 | Auto | API | `backend/tests/test_fees.py` › *test_fee_change_applies_from_its_month_only* | Pass |
| FEE-05 | M3 | Student adds/drops a subject mid-month | Current month unchanged; change applies next month | P0 | Auto | API | `backend/tests/test_fees.py` › *test_subject_added_mid_month_starts_next_month* | Pass |
| FEE-06 | M3 | Student joins on 20th of month | Full amount shown by default; HM can override with reason | P0 | Auto+Manual | All | `backend/tests/test_fees.py` › *test_joining_on_the_20th_gets_the_full_month_and_hm_can_override* | Pass |
| FEE-07 | M3 | Student leaves (status LEFT, leave date) | Dues up to leaving month only; HM can edit last month | P0 | Auto | API | `backend/tests/test_fees.py` › *test_leaving_stops_dues_after_the_leaving_month* | Pass |
| FEE-08 | M3 | HM overrides a month's amount | Final amount updated, reason + HM name stored, audit row | P0 | Auto | API | `backend/tests/test_fees.py` › *test_joining_on_the_20th_gets_the_full_month_and_hm_can_override* (reason, HM, audit row) | Pass |
| FEE-09 | M3 | Dues job run twice for same month | No duplicate dues | P0 | Auto | API | `backend/tests/test_fees.py` › *test_generation_is_idempotent* | Pass |
| FEE-10 | M3 | Backdated join date (past months) | No silent dues; HM must click 'Generate from join month' | P1 | Auto | API | `backend/tests/test_fees.py` › *test_backdated_join_needs_explicit_backfill* | Pass |

### Payment

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| PAY-01 | M3 | HM records cash payment for oldest pending month | Month marked PAID; balance updated | P0 | Auto+Manual | All | `backend/tests/test_payments.py` › *test_cash_payment_for_the_oldest_month*; `e2e/fees.spec.ts` › *HM records a cash payment…* | Pass |
| PAY-02 | M3 | Partial payment | Month PARTIAL with correct remaining | P0 | Auto | API | `backend/tests/test_payments.py` › *test_partial_payment* | Pass |
| PAY-03 | M3 | Payment covers 3 months (FIFO) | Oldest months cleared first | P0 | Auto | API | `backend/tests/test_payments.py` › *test_one_payment_covers_three_months_fifo* | Pass |
| PAY-04 | M3 | Overpayment | Extra goes to credit; auto-applied to next month's due | P0 | Auto | API | `backend/tests/test_payments.py` › *test_overpayment_becomes_credit_and_is_used_next_month* | Pass |
| PAY-05 | M3 | Double tap / retry on Save | Only one payment (idempotency key) | P0 | Auto+Manual | All | `backend/tests/test_payments.py` › *test_double_tap_creates_one_payment*; UI keeps one key per dialog | Pass |
| PAY-06 | M3 | Payment date in future / zero / negative | Rejected with clear message | P1 | Auto | API | `backend/tests/test_payments.py` › *test_bad_amounts_and_dates_are_rejected* | Pass |
| PAY-07 | M3 | HM voids a payment with reason | Allocations reversed, dues reopened, invoice VOID, number not reused | P0 | Auto | API | `backend/tests/test_payments.py` › *test_void_reverses_allocations_and_never_reuses_the_number* | Pass |
| PAY-08 | M3 | 20 payments submitted in parallel | All succeed; invoice numbers sequential, no gaps/duplicates | P0 | Auto | API | `backend/tests/test_payments.py` › *test_parallel_payments_get_sequential_invoice_numbers* | Pass |

### Invoice

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| INV-01 | M3 | Invoice PDF after payment | Data matches DB: name, father, class, roll, period, lines, amount | P0 | Auto+Manual | All | `backend/tests/test_invoices.py` › *test_invoice_pdf_matches_the_payment* (pypdf text check); manual look on paper | Pass |
| INV-02 | M3 | Student with Hindi name | Devanagari renders correctly in PDF | P0 | Manual | All | Automated part: `backend/tests/test_invoices.py` › *test_hindi_name_renders_with_the_devanagari_font* (font embedded, text extracts). Manual: look at the PDF | In progress |
| INV-03 | M3 | Join/leave month invoice | Join or leave date and period covered printed | P1 | Manual | All | Manual (period, join/leave lines print when inside the period; logic in `invoices/service.py::build_context`) | Not started |
| INV-04 | M3 | Student opens View and Download | Both work on Android, iPhone and laptop | P0 | Manual | All | Manual on Android, iPhone, laptop. Automated part: `e2e/fees.spec.ts` (View opens a 5-minute signed PDF URL on Chromium + WebKit) | In progress |
| INV-05 | M3 | Signed link used after 5 min | Access denied | P1 | Auto | API | `backend/tests/test_invoices.py` › *test_signed_link_is_short_lived_and_scoped* (1-second URL refused after expiry; API links are 300 s) | Pass |
| INV-06 | M3 | PDF render fails (simulate storage down) | Payment still saved; 'PDF pending'; regenerate works | P1 | Auto | API | `backend/tests/test_invoices.py` › *test_pdf_failure_keeps_the_payment_and_regenerate_fixes_it*, *test_keepalive_retries_pending_pdfs* | Pass |
| INV-07 | M6 | Pay via UPI link (flag on) | UPI app opens with correct amount + note; QR on desktop | P2 | Manual | Android/iPhone | Auto: `backend/tests/test_upi.py` (link amount/note, claims approve/reject); `e2e/reports.spec.ts` (link href, claim → HM approves). Manual: tap the link on a real Android + iPhone and scan the desktop QR | In progress |

### Student attendance

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| ATT-01 | M5 | Teacher marks class attendance (bulk) | All saved; re-save updates, no duplicates | P0 | Auto+Manual | All | `backend/tests/test_attendance.py` › *test_bulk_mark_and_resave_updates_without_duplicates*; `e2e/attendance.spec.ts` (teacher marks the register, parent sees the day). Manual: mark a 40-student class on a real phone | Pass |
| ATT-02 | M5 | Teacher marks a non-assigned class | 403 | P0 | Auto | API | `backend/tests/test_attendance.py` › *test_teacher_cannot_mark_a_class_they_do_not_teach* | Pass |
| ATT-03 | M5 | Marking on holiday / weekly off | 422 with message; HM can override | P1 | Auto | API | `backend/tests/test_attendance.py` › *test_holidays_and_weekly_offs_are_refused_unless_hm_overrides* | Pass |
| ATT-04 | M5 | Teacher edits after edit window | Refused; HM can edit; audit keeps old value | P1 | Auto | API | `backend/tests/test_attendance.py` › *test_edit_window_for_teachers_and_hm_any_date_with_audit* | Pass |
| ATT-05 | M5 | Monthly report numbers | Working days, present, absent, half-day = 0.5, % correct | P0 | Auto | API | `backend/tests/test_attendance.py` › *test_monthly_report_numbers* | Pass |
| ATT-06 | M5 | 1st of month job | Every student gets 'report ready' notification; PDF downloads | P0 | Auto+Manual | All | `backend/tests/test_attendance.py` › *test_monthly_notify_job_and_pdf_report*; `e2e/attendance.spec.ts` (PDF download). Manual: open the PDF on a real phone, check Hindi names | Pass |
| ATT-07 | M5 | Student joined mid-month | Not listed / not counted before join date | P1 | Auto | API | `backend/tests/test_attendance.py` › *test_mid_month_joiner_is_not_listed_or_counted_before_joining* | Pass |

### Teacher attendance

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| TAT-01 | M5 | Teacher taps Mark present | Today's record with server time; second tap idempotent | P0 | Auto+Manual | All | `backend/tests/test_attendance.py` › *test_teacher_checks_in_once_with_server_time*; `e2e/attendance.spec.ts` (home check-in, HM sees it) | Pass |
| TAT-02 | M5 | Teacher tries past/future date via API | Rejected; client date ignored | P0 | Auto | API | `backend/tests/test_attendance.py` › *test_teacher_checks_in_once_with_server_time* (client date ignored; past day and old note refused) | Pass |
| TAT-03 | M5 | HM edits a teacher's day | Saved with source HEADMASTER; audit row | P0 | Auto | API | `backend/tests/test_attendance.py` › *test_hm_edits_a_teacher_day_and_unmarked_days_stay_not_marked* | Pass |
| TAT-04 | M5 | Day with no record | Shown as 'Not marked' in report | P1 | Auto | API | `backend/tests/test_attendance.py` › *test_hm_edits_a_teacher_day_and_unmarked_days_stay_not_marked* | Pass |

### Notices & files

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| NOT-01 | M4 | Teacher posts PDF to own class | Only that class's students get inbox item + push | P0 | Auto+Manual | All | `backend/tests/test_notices.py` › *test_teacher_posts_pdf_to_own_class_only_that_class_hears*; `e2e/notices.spec.ts` (inbox item + file). Push part: manual (NOT-05/06) | Pass |
| NOT-02 | M4 | Teacher posts to one student | Only that student sees it | P0 | Auto | API | `backend/tests/test_notices.py` › *test_teacher_posts_to_one_student* | Pass |
| NOT-03 | M4 | File > 10 MB or .exe renamed to .pdf | Rejected (size / magic-byte check) | P0 | Auto | API | `backend/tests/test_notices.py` › *test_bad_files_are_rejected* | Pass |
| NOT-04 | M4 | Student opens notice | Marked read; teacher sees read count | P1 | Auto+Manual | All | `backend/tests/test_notices.py` › *test_opening_marks_read_and_teacher_sees_the_count*; `e2e/notices.spec.ts` shows 'Read by 0 of N' | Pass |
| NOT-05 | M4 | Push on Android Chrome (installed PWA) | Notification arrives; tap opens the notice | P0 | Manual | Android | Manual: Android Chrome, installed PWA, with VAPID keys set (DEPLOYMENT.md §5) | Not started |
| NOT-06 | M4 | Push on iPhone (Home Screen PWA, iOS 16.4+) | Notification arrives after permission granted | P0 | Manual | iPhone | Manual: iPhone home-screen PWA (iOS 16.4+), with VAPID keys set | Not started |
| NOT-07 | M4 | Expired push subscription | Removed after 404/410; inbox still has the item | P2 | Auto | API | `backend/tests/test_notifications.py` › *test_expired_subscription_is_removed_and_inbox_keeps_the_item*, *test_transient_failures_retry_three_times_then_give_up* | Pass |

### Teacher payments

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| PAYT-01 | M6 | HM records teacher payment (month, date, amount) | Saved; teacher sees it in own history | P0 | Auto+Manual | All | `backend/tests/test_payroll.py` › *test_hm_records_payments_and_teachers_see_only_their_own*; `e2e/reports.spec.ts` (HM records, teacher sees it in My payments) | Pass |
| PAYT-02 | M6 | Teacher requests another teacher's payments | 404 | P0 | Auto | API | `backend/tests/test_payroll.py` › *test_hm_records_payments_and_teachers_see_only_their_own* (404 by id and by teacher filter) | Pass |
| PAYT-03 | M6 | HM voids a teacher payment | Status VOID with reason; totals updated | P1 | Auto | API | `backend/tests/test_payroll.py` › *test_hm_voids_a_payment_and_totals_follow* | Pass |

### Security & data

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| SEC-01 | M7 | SQL injection strings in search/filters | No error leak; no data change | P0 | Auto | API | `backend/tests/test_security.py` › *test_injection_strings_in_search_and_filters_are_just_text* (search, status, class_id, entity filters; row count unchanged; `%`/`_` literal), *test_like_pattern_escaping* | Pass |
| SEC-02 | M1 | Secrets scan of repo | No keys/passwords committed | P0 | Auto | Repo | CI job `secrets`: gitleaks v8.30.1 over full git history with `.gitleaks.toml` | Pass |
| SEC-03 | M1 | Audit log for create/update/delete/void | Actor, before/after, time recorded | P0 | Auto | API | `test_audit_and_errors.py` › *test_audit_rows_record_actor_before_after_and_time*, *test_audit_log_is_append_only_in_the_database*; `test_teachers.py` › *test_hm_creates_teacher_who_must_change_password*; `test_school_config.py` › *test_hm_reads_and_updates_settings_with_audit* | Pass |
| SEC-04 | M7 | Security headers + CORS | CSP, HSTS present; other origins blocked | P1 | Auto | API | `backend/tests/test_security.py` › *test_security_headers_on_every_api_response* (CSP, nosniff, DENY, no-store; HSTS in production), *test_cors_allows_only_the_frontend_origin*. SPA CSP in `frontend/vercel.json`, also served by `vite preview`, so the whole E2E suite runs under it | Pass |
| SEC-05 | M7 | Logs contain no full phone numbers | Phones masked | P1 | Manual | Logs | Auto: `backend/tests/test_audit_and_errors.py` › *test_phone_numbers_are_masked_in_log_output*. Manual: after deploy, check Render logs for a login request show `98xxxxxx10` | In progress |

### Platform & UI

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| PLT-01 | M0 | Install PWA on Android Chrome | Installs; opens full-screen with icon | P0 | Manual | Android | Manual on phone. Automated pre-check: `frontend/e2e/smoke.spec.ts` › *Chromium reports the app as installable (PLT-01 pre-check)* | In progress |
| PLT-02 | M4 | Add to Home Screen on iPhone Safari | Installs; app opens standalone | P0 | Manual | iPhone | Manual on iPhone Safari. The in-app guide ('Share → Add to Home Screen') shows when not installed | Not started |
| PLT-03 | M7 | Layouts at 360px, 390px, laptop | No overflow / horizontal scroll | P0 | Auto+Manual | All | `frontend/e2e/layout.spec.ts`: every main screen of each role has no horizontal scroll at 360×800, 390×844 (Chromium + WebKit) and 1366×768 (project `chromium-laptop`); `smoke.spec.ts` login page. Manual: glance on the owner's phone | Pass |
| PLT-04 | M7 | Playwright E2E on Chromium + WebKit | All role flows pass on both engines | P0 | Auto | CI | CI job `e2e`: auth, students/intake, fees/invoices, attendance, notices, payroll/UPI/reports, offline, layout specs on Chromium + WebKit, both phone sizes | Pass |
| PLT-05 | M7 | Offline / server waking up (cold start) | Friendly banner/loader; no crash; retry works | P1 | Manual | All | Auto: `frontend/e2e/offline.spec.ts` (offline start-up shows saved fees + banner; back online resumes; logout wipes the copy). The 'waking up' + retry state: `ServerStatus`/Splash. Manual: first request after Render sleeps | In progress |

### Load & limits

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| PERF-01 | M7 | Seed 500 students x 12 months | Class fee view loads < 2 s on phone | P0 | Manual | Android | Seed: `make seed` (500 students × 12 months: 5,748 dues, 5,089 payments + invoices, 144,711 attendance rows). Local API: class fee view p95 215 ms. Manual: open Fees on a mid-range Android over 4G after deploy | In progress |
| PERF-02 | M7 | List endpoints p95 | < 500 ms locally | P1 | Auto | API | `backend/scripts/perf_check.py` on the seed (2026-11-29, 30 calls each): worst p95 215 ms (class fee view), dashboard 208 ms, everything else < 100 ms. EXPLAIN: dashboard attendance uses `ix_student_attendance_class_date`; defaulters aggregate 2 ms. `tests/test_indexes.py` keeps every FK/tenant table indexed | Pass |
| PERF-03 | M7 | Storage after 500 invoices | Usage noted; within free 1 GB | P2 | Manual | Ops | Estimate: invoice PDF ≈ 25-40 KB → 500 invoices ≈ 15-20 MB of the 1 GB Supabase Storage. The demo DB dump is 10.8 MB for 500 students × 12 months. Manual: read Supabase Storage usage after real use | In progress |

### Ops

| ID | M | Test case | Expected result | P | Type | Platform | Coverage | Status |
|---|---|---|---|---|---|---|---|---|
| OPS-01 | M7 | Weekly backup job | Dump created | P0 | Auto | CI | `.github/workflows/backup.yml` (weekly pg_dump → AES-256 gpg → 90-day artifact; actionlint-clean). Needs `BACKUP_DATABASE_URL` + `BACKUP_PASSPHRASE` secrets, then **Run workflow** once | In progress |
| OPS-02 | M7 | Restore backup on scratch DB | Data intact, app runs | P0 | Manual | Ops | Local drill 2026-11-29 on the demo DB: pg_dump (10.8 MB) → gpg encrypt → sha256 check → decrypt (byte-identical) → pg_restore into a scratch DB → row counts identical for 9 tables, alembic head + audit trigger present → API started on it and `perf_check` passed. Owner: repeat once with a Supabase backup (DEPLOYMENT.md §6) | Pass |
| OPS-03 | M3 | Monthly dues cron (GitHub Actions) | Runs on 1st; idempotent | P0 | Auto | CI | `.github/workflows/cron-jobs.yml` (daily 00:30 IST; the YAML was unparseable until M6, now fixed and guarded by actionlint in CI, D-096) + `backend/tests/test_fees.py` › *test_generation_is_idempotent*. Live: after deploy, Actions → Scheduled jobs → Run workflow | In progress |
| OPS-04 | M7 | Deploy: Vercel + Render + Supabase | Live URL works on phone and laptop | P0 | Manual | All | Ready: `render.yaml`, `frontend/vercel.json`, DEPLOYMENT.md §3 step by step + §3.6 checklist. Needs the owner's Supabase/Render/Vercel accounts | Not started |

/**
 * VidyaLedger: Google Form → admission queue (brief §8.1).
 *
 * Every form submission is POSTed to the app, signed with the school's intake secret.
 * Submissions land in the app's "Admission queue" for a teacher/headmaster to review.
 *
 * Setup (5 minutes): docs/DEPLOYMENT.md → "Google Form admissions".
 *   1. Form editor → ⋮ → Apps Script. Replace everything with this file.
 *   2. Fill CONFIG below (values from the app: More → Settings → Google Form admissions).
 *   3. Run `installTrigger` once and allow the permissions.
 *   4. Submit a test response; it appears in the app's Admission queue.
 */

const CONFIG = {
  // Full URL: your app address + the webhook path shown in Settings.
  WEBHOOK_URL: 'https://YOUR-APP.vercel.app/api/v1/intake/google-form/YOUR_SCHOOL_CODE',
  // The intake secret shown in Settings. Keep it private.
  SECRET: 'PASTE-THE-INTAKE-SECRET-HERE',
  // Exact question titles in your form → the field the app expects.
  // Change the right-hand side if your questions are worded differently.
  QUESTIONS: {
    student_name: "Student's full name",
    father_name: "Father's name",
    student_phone: "Student's mobile number (optional)",
    father_phone: "Father's mobile number",
    class: 'Class',
    subjects: 'Subjects',
    join_date: 'Date of joining',
    address: 'Address (optional)',
    dob: 'Date of birth (optional)',
    consent: 'Consent',
  },
};

/** Trigger handler: runs on every submission. */
function onFormSubmit(e) {
  const answers = {};
  e.response.getItemResponses().forEach(function (itemResponse) {
    answers[itemResponse.getItem().getTitle()] = itemResponse.getResponse();
  });

  const fields = {};
  Object.keys(CONFIG.QUESTIONS).forEach(function (key) {
    const title = CONFIG.QUESTIONS[key];
    fields[key] = Object.prototype.hasOwnProperty.call(answers, title) ? answers[title] : '';
  });

  sendToVidyaLedger_({
    external_id: e.response.getId(), // makes re-deliveries idempotent
    submitted_at: e.response.getTimestamp().toISOString(),
    fields: fields,
    raw: answers, // kept for the reviewer, never trusted blindly
  });
}

/**
 * Signs and sends one payload. Signature = hex HMAC-SHA256(secret, timestamp + "." + body).
 * Retries while the free-tier server wakes up (~1 minute); stays within the server's
 * 5-minute replay window.
 */
function sendToVidyaLedger_(payload) {
  const body = JSON.stringify(payload);
  const timestamp = String(Math.floor(Date.now() / 1000));
  const signature = toHex_(
    Utilities.computeHmacSha256Signature(timestamp + '.' + body, CONFIG.SECRET, Utilities.Charset.UTF_8),
  );

  let lastError = '';
  for (let attempt = 0; attempt < 4; attempt++) {
    const response = UrlFetchApp.fetch(CONFIG.WEBHOOK_URL, {
      method: 'post',
      contentType: 'application/json',
      payload: body,
      headers: { 'X-Timestamp': timestamp, 'X-Signature': signature },
      muteHttpExceptions: true,
    });
    const code = response.getResponseCode();
    if (code === 200 || code === 201) return;
    lastError = code + ' ' + response.getContentText().slice(0, 300);
    if (code < 500 && code !== 429) break; // 401/403/404/422 won't fix themselves
    Utilities.sleep(15000 * (attempt + 1));
  }
  // Throwing makes Google email the form owner about the failed run.
  throw new Error('VidyaLedger webhook failed: ' + lastError);
}

function toHex_(bytes) {
  return bytes
    .map(function (b) {
      return ('0' + (b & 0xff).toString(16)).slice(-2);
    })
    .join('');
}

/** Run once from the editor (▶ Run → installTrigger) to start sending submissions. */
function installTrigger() {
  const form = FormApp.getActiveForm();
  ScriptApp.getProjectTriggers().forEach(function (trigger) {
    if (trigger.getHandlerFunction() === 'onFormSubmit') ScriptApp.deleteTrigger(trigger);
  });
  ScriptApp.newTrigger('onFormSubmit').forForm(form).onFormSubmit().create();
}

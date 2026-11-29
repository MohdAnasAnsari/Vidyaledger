# Google Form → admission queue

[`Code.gs`](Code.gs) is an Apps Script bound to the school's admission Google Form. On every
submission it POSTs the answers to `POST /api/v1/intake/google-form/{school_code}`. Each request is
signed with `X-Timestamp` and `X-Signature = hex HMAC-SHA256(intake secret, "{timestamp}.{body}")`.
The server refuses bad signatures and requests older than 5 minutes, and treats a re-delivered
response (same form response id) as idempotent.

Step-by-step setup for the Headmaster: [docs/DEPLOYMENT.md → Google Form admissions](../../docs/DEPLOYMENT.md#4-google-form-admissions-headmaster).

# Google Form → API webhook

`Code.gs` arrives in **M2** (brief §8.1). It installs an `onFormSubmit` trigger that POSTs each
response to `POST /api/v1/intake/google-form/{school_code}`. The request is HMAC-signed and
timestamped. Setup steps for the Headmaster will go in `docs/DEPLOYMENT.md`.

# Fixes and changes: inline messages and related bugs

This document records what was changed in the review and fix sessions, why, how to check it, and what is
still open. Later changes: the end-to-end script is called `tests/test_ehr.py` again (PR #20), and the
follow-up fixes after PR #17 are listed in `TESTING.md`, section 7 (bugs 15 to 25). The detailed test documentation is in [`TESTING.md`](TESTING.md).

## 1. Summary

| # | Change | Status |
|---|---|---|
| A | Code review: bugs and weaknesses found and verified | Done (findings in section 5) |
| B | Issue #8: email is checked in the browser on the registration form, with the message under the field | Done, already merged into `main` (commit "fix/8") |
| C | **All field errors appear directly under their field instead of a banner at the top** | Done in this delivery |
| D | Bug: a rejected image type crashed the patient form with HTTP 500 | Fixed in this delivery |
| E | `tests/manual_test_ehr.py` did not run to the end | Fixed in this delivery |

## 2. Change C: messages under the field, not at the top

### 2.1 Problem

The server collected errors and showed them as red banners at the top of the page
(`flash(..., "danger")`). On a long form (patient record) the banner was far away from the field, and on
the login page the message did not say where to look. The registration page even showed every error
twice (banner and field).

### 2.2 How it works now

1. The view collects the errors in a dictionary `errs = {field_name: message}`.
2. The view passes `errs` to the template.
3. The template adds `is-invalid` (red border) to the input and prints the message directly below it.
   Two small macros in `templates/_macros.html` do this:

```jinja
{% from "_macros.html" import inv, fb %}
<input class="form-control{{ inv(errs, 'email') }}" id="email" name="email" ...>
{{ fb(errs, 'email', 'Enter a valid email address.') }}   {# third argument = text for the browser-side check #}
```

A message for the whole form (key `_form`, e.g. "Too many attempts") is printed just above the submit
button with `{{ form_error(errs) }}`.

`static/js/app.js` does two things for these messages: it jumps to the first field with an error (so it
is visible on a long form) and removes the red border and message as soon as the user edits that field.

To add a message for a new field: set `errs["field"] = "text"` in the view, then use `inv` and `fb` in
the template. Nothing else is needed.

### 2.3 Where each message appears now

| Form | Message | Appears |
|---|---|---|
| Sign in | Wrong username or password | Under the password box (the same text for a wrong username, so it does not reveal which one is wrong) |
| Sign in | Please confirm your email address first | Under the username box |
| Sign in | Too many attempts | Above the Sign in button |
| Forgot password | Too many attempts | Under the email box |
| Register | Full name, username (format, already taken), email, password rules, passwords do not match | Under the respective box |
| Reset password | Password rules, passwords do not match | Under the password box / the repeat box (both at once) |
| Patient form | First/last name, date of birth, phone, weight, height, heart rate, blood pressure, text too long, image type, billing status, sex | Under the respective field. "Both blood pressure values must be provided" appears under the box that is still empty |
| Survey | Unanswered question | Under that question (red frame). The answers already given are kept |

### 2.4 What stays at the top, and why

Messages that are not about a field remain banners, because there is no field to attach them to, and most
arrive after a redirect to another page: "Patient record created / updated / deleted", "Email confirmed",
"You have been signed out", "Password updated", "Check your inbox...", "If this address is registered...",
"This link is invalid or expired", "Please sign in to continue", and the demo-mode email link.
These can be moved as well if wanted.

## 3. Change D: crash on a rejected image type

`parse_patient_form` returned without the key `image_file` when the uploaded file had a wrong extension
(for example `evil.php`). `patient_create` and `patient_edit` then raised `KeyError: 'image_file'`,
which the user saw as HTTP 500 instead of the message "Image must be PNG, JPG, GIF or WEBP."
Fix: the function now starts with `d["image_file"] = old_image`. Found because
`tests/manual_test_ehr.py` crashed at exactly this step. Tests:
`test_create_with_wrong_image_type_*`, `test_edit_with_wrong_image_type_*`.

## 4. Change E: manual end-to-end script

`tests/manual_test_ehr.py` ended with an error because the password-reset step (merged in the session fix)
correctly ends the old session, but the script kept using it. The script now signs in again before the
delete step. After this change and change D the script prints `ALL TESTS PASSED`.

## 5. Findings from the review that are NOT fixed yet

Verified against the code in this delivery. None of these was changed, because they were outside the task.

| # | Finding | Where | Effect | Suggested fix |
|---|---|---|---|---|
| 1 | **Fixed in PR #20** (limit now applies to POST only). The rate limit also counted page views, not only sign-in attempts. Opening `/login` or `/forgot` six times within a minute shows the 429 page instead of the form (reproduced with a stand-in limiter; Flask-Limiter applies a limit to all methods unless told otherwise) | `@limiter.limit(...)` on `login` and `forgot` | A normal user can be locked out of the page | Add `methods=["POST"]` to both decorators and check in the browser |
| 2 | A non-ASCII CSRF token (`_csrf=é`) causes HTTP 500 instead of 400 | `csrf_protect` | Server error from a crafted request | Compare `.encode()` bytes in `secrets.compare_digest` |
| 3 | **Fixed** (random key when `SECRET_KEY` is not set, see `SECURITY.md` section 6). Default `SECRET_KEY` is public (`dev-only-change-me`) | top of `app.py` | If the variable is not set in production, session cookies can be forged | Generate a random key or refuse to start |
| 4 | **Fixed** (full email printed only in demo mode, see `SECURITY.md` section 7). `send_mail` always prints the full email, including confirm and reset links, to the console | `send_mail` | Account takeover for anyone who can read the logs | Print only in demo mode |
| 5 | `/sus/results` is public and shows participant names and comments | `sus_results` | Privacy | Require login or hide names |
| 6 | Searching `%` or `_` matches every patient (wildcards are not escaped) | `patients()` | Unexpected results, not SQL injection (queries are parameterised) | Escape and add `ESCAPE` |
| 7 | `datetime.utcnow()` is deprecated (about 90 warnings per test run) | `now()`, `make_token` | Warnings now, removal in a future Python | `datetime.now(timezone.utc)` |
| 8 | **Fixed in PR #31, finding corrected** (see `SECURITY.md` section 8). `?next=/\evil.example` is not rejected by the check. Testing showed that the backslash is encoded by Flask and not exploitable, but a tab (`/%09/evil.example`) led to another website and a newline (`/%0A/...`) crashed the login with HTTP 500 | `login` | Open redirect (phishing); server error | Reject backslashes and control characters; implemented as `safe_next()` |

## 6. Files touched

Compared with the clone received (`EHR-project_8136aa.zip`). Nothing else was changed.

**Application**

| File | Status | What |
|---|---|---|
| `app.py` | modified | `errs` dictionaries in `login`, `register`, `reset`, `forgot` (429), `sus`, `parse_patient_form`, `patient_create`, `patient_edit`; banner flashes for field errors removed; image bug fixed |
| `templates/_macros.html` | **new** | `inv`, `fb`, `form_error` |
| `templates/login.html` | modified | inline messages, username kept after an error |
| `templates/register.html` | modified | inline messages for every field |
| `templates/_pwfields.html` | modified | inline messages for the two password boxes (register and reset) |
| `templates/forgot.html` | modified | message under the email box |
| `templates/sus.html` | modified | message and red frame per question, answers kept |
| `templates/patient_form.html` | modified | message under every field |
| `static/js/app.js` | modified | jump to first error, clear message on edit |

**Tests and documentation**

| File | Status | What |
|---|---|---|
| `tests/test_inline_errors.py` | **new** | 36 tests: message, placement, no banner, nothing saved |
| `tests/manual_test_ehr.py` | modified | signs in again after the password reset |
| `docs/FIXES.md` | **new** | this document |
| `docs/TESTING.md` | modified | section 5.5, manual test 6.7, bugs 13 and 14, corrected file name |
| `README.md` | modified | test table: new file, corrected file name |

Not changed: `requirements.txt`, `static/css`, `seed_demo.py`, all other templates and tests.

## 7. How to verify

```bash
pip install -r requirements.txt pytest
python -m pytest tests/ -v            # 123 tests: 87 existing + 36 new
python tests/test_ehr.py              # must end with ALL TESTS PASSED (renamed back in PR #20)
```

Browser check (the automated tests cannot see colours or the date picker; see `TESTING.md` 6.7):

1. `/login`: wrong password. Red message under the password box, no banner at the top.
2. `/register`: submit empty, then a weak password, then two different passwords.
3. `/patients/new`: heart rate `500`, phone `abc`, systolic `100` with diastolic empty, no sex, a `.php` file as image. Each message under its own field, the page scrolls to the first one, and the message disappears when you edit that field.
4. `/sus`: leave questions 4 and 9 empty. Red frame and message under those two only.

## 8. Notes on how this was tested

- Result in the review environment: 123 of 123 tests pass, and `manual_test_ehr.py` passes.
- The new tests were run against the original clone as a negative control: 30 of 36 fail there
  (the 6 that pass check things that were already correct, such as "a fresh page shows no error").
- Flask-Limiter was not installable in the review environment. A small stand-in with the same behaviour
  (count per key, 429 after 5 per minute) was used, so please run `python -m pytest tests/ -v` once with the
  real package. The rate-limit tests are the ones to watch.
- The JavaScript was checked for syntax only and not run in a browser; that is why the browser check in
  section 7 is part of this document.

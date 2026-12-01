# Testing documentation

This document describes how the EHR application was tested: why testing matters for health software,
which testing methods were used and what they are called in software engineering, every automated test
with its purpose, the manual tests, and the bugs that testing found.

## 1. Why testing matters in health software

An EHR stores data that clinical decisions are based on. Software errors therefore have consequences
beyond inconvenience:

| Risk | Example from this project | Protected by |
|---|---|---|
| **Data integrity**: clinical data is lost or wrong | A failed edit deleted a patient's radiology image (bug 1) | CRUD and image tests |
| **Confidentiality**: data reaches the wrong person | A doctor opening another doctor's patient; account enumeration | Access-control and security tests |
| **Availability**: the system fails when needed | A crash when an image file is missing | Robustness tests |
| **Validity of input**: implausible values are stored | A blood pressure of 999 or a birth date in the future | Validation tests |

Two frameworks make testing an explicit obligation:

- **EU GDPR, Article 32(1)(d)** requires "a process for regularly testing, assessing and evaluating the
  effectiveness of technical and organisational measures" for processing personal data. Health data is a
  special category (Article 9). The automated test suite is such a process: it checks the security measures
  on every run.
- **IEC 62304** (medical device software life cycle) structures verification into unit verification,
  integration testing and system testing, with traceability from requirements to tests. An EHR is not
  necessarily a medical device, but IEC 62304 is the reference model for verifying health software, and
  this project follows the same levels (section 2.3).

## 2. Testing methods

### 2.1 Test-first bug fixing (Test-Driven Development, "red, green")

**Professional name:** Test-Driven Development (TDD), with the cycle *red - green - refactor*.
When applied to a known bug, the first test is called a **bug reproduction test** or **failing test**.

**Idea:** before changing the code, write a test that describes the correct behaviour and run it.
It must fail (red), which proves that the bug exists and that the test detects it. Then fix the code until
the test passes (green). Clean up afterwards if needed (refactor), with the test as a safety net.

**Why it improves testing:** a test that has never failed may not test anything. Red first proves the test
is effective; green afterwards proves the fix works. In this project every bug fix (section 7) followed
this cycle.

### 2.2 Validating a test that passes immediately (negative control)

**Professional name:** sanity check of the test, also called a **negative control**. The systematic,
automated version of the idea is **mutation testing**: deliberately introduce small errors into the code and
check that the tests notice them.

**Idea:** when a test passes on the first run (because the code is already correct), change the input or
the code temporarily so that the test *should* fail, and confirm that it does.

**Examples:** the date-of-birth test was checked with a valid date (it failed as expected); the
unconfirmed-login test was checked with the correct password and with the two checks in `login()` swapped
(both failed as expected).

### 2.3 Test levels (test pyramid)

| Level | What it tests | Tools | Share in this project |
|---|---|---|---|
| **Unit tests** | One function in isolation, no database or web request (e.g. `age()`) | pytest | few |
| **Integration tests** | A route end to end: request, validation, database, files, response | pytest, Flask test client | most |
| **System / end-to-end tests** | A full user flow through the application | `tests/test_ehr.py`, manual browser tests | few |

Many fast unit and integration tests and few slow end-to-end tests give fast feedback while still covering
real use. These levels correspond to unit verification, integration testing and system testing in IEC 62304.

### 2.4 Regression testing

**Idea:** once a bug is fixed, its test stays in the suite and runs every time. If a later change brings the
bug back, the test fails immediately.

**Why it matters:** with seven team members editing the same files, regressions are likely. The full suite
runs in a few seconds, so it can be run before every commit.

### 2.5 Test design techniques

| Technique | Idea | Example |
|---|---|---|
| **Equivalence partitioning** | Inputs that the code treats the same way form a class; one test per class is enough | Valid patient, invalid sex, non-numeric weight |
| **Boundary value analysis** | Errors are most likely at the edges of allowed ranges | Image just over 5 MB; date of birth in the future |
| **Negative testing** | Check that invalid input and unauthorised actions are *rejected* | Missing CSRF token, another doctor's patient, delete via GET |
| **Parametrised tests** | One test function runs once per input case | `test_create_rejects_invalid_input` runs for 7 invalid inputs |
| **One change per test** | Start from valid data and change only the field under test | `create_patient(doc_a, bp_sys="999")` |

### 2.6 Test structure and isolation

- **Arrange - Act - Assert:** each test prepares a situation, performs one action, and checks the result.
- **Fixtures and isolation:** every test receives a fresh temporary database and upload folder (fixture `app`).
  Tests cannot influence each other, and the real `ehr.db` is never touched.
- **Independence from the environment:** the tests force demo mode (`SMTP_HOST=""` in the app config), so the
  result does not depend on the terminal. Before this, a test run with the mail settings loaded sent 6 real
  emails to fake addresses and `tests/test_ehr.py` failed. Verified with an unreachable SMTP server
  (`127.0.0.1`, port 1): 6 send attempts before the fix, 0 after.
- **Checking all storage places:** tests that involve images check both the database row and the file on disk,
  because the bugs found were inconsistencies between the two.

### 2.7 Test doubles and environment simulation

**Professional name:** test doubles (umbrella term for stubs, mocks and spies), implemented with pytest's
`monkeypatch`.

| Double | Idea | Example |
|---|---|---|
| **Stub** | Replace a dependency with a fixed answer | `send_mail` replaced by a function that returns `True`, to simulate a working email server without network or account |
| **Spy** | Wrap the real function and record its calls | `check_password_hash` (login) and `generate_password_hash` (registration) wrapped to count calls in the timing tests |
| **Environment simulation** | Change request properties | `environ_base={"REMOTE_ADDR": "203.0.113.5"}` simulates a browser on another computer |
| **Fake clock** | Replace the time function with one the test controls | `epoch()` replaced by a clock that the test moves forward (`clock.now += 31 * MIN`), to test the session time limits without waiting |
| **Fake object** | Replace a dependency with a small working stand-in | `FakeSMTP` accepts the connection, `starttls()`, `login()` and the message without any network, so real email mode can be tested |
| **Output capture** | Record what the code prints to the console | pytest's `capsys` collects the console output, to check that no reset link is printed in real email mode |
| **Fault injection** | Make a component fail on purpose | A trigger in the test database aborts every delete, to check that a failed delete keeps the record and its image (bug 10) |

**Why:** tests stay fast, deterministic and independent of external systems. Behaviour that cannot be tested
reliably this way (real email delivery) is tested manually.

### 2.8 Testing the cause instead of the symptom

**Idea:** when the symptom cannot be measured reliably, test the cause.
For the timing attack (`docs/SECURITY.md`, section 4), response times vary with machine load, so a timing
assertion would be a **flaky test** (passes and fails randomly). The tests instead count whether the password
hash check runs, which is deterministic.

### 2.9 Security testing

Security requirements are tested like functional requirements: access control between doctors, CSRF
protection, login required, delete only via POST, account enumeration through messages, page content and
timing, forged session cookies. The test cases follow the OWASP Web Security Testing Guide. Details: `docs/SECURITY.md`.
Some security tests simulate the attack itself (for example a forged cookie, `TESTING.md` 6.10), and check it
succeeds on the old code and fails on the fixed code.

### 2.10 Coverage analysis

**Professional name:** statement coverage (a white-box metric), measured with `coverage.py`.

**Idea:** coverage shows which lines of `app.py` no test executes; those are candidates for new tests.
Coverage shows what was *run*, not whether results were *checked*, so it guides testing but does not replace
meaningful assertions.

### 2.11 Debugging

The first bug was found and diagnosed with a standard debugging procedure:

1. **Reproduce** the failure on purpose with known steps.
2. **Instrument** the code with temporary output (`print`) to observe the order of events.
3. **Find the root cause** (root cause analysis): the first point where the program state differs from the expectation.
4. **Fix** the cause, not the symptom, and **verify** with the reproduction steps and an automated test.

### 2.12 Manual and exploratory testing

Some behaviour depends on external systems or on human perception and is tested manually:
real email delivery via SMTP, the user interface in the browser, and the complete demo flow.
Exploratory testing (trying unusual actions without a script) raised several of the questions that led to new tests.

### 2.13 Static analysis

`ruff` and `pylint` check the code without running it (style, unused code, risky constructs).
They complement tests but do not replace them.

### 2.14 Usability evaluation

The System Usability Scale (SUS) questionnaire at `/sus` evaluates usability with real participants.
Results and the score calculation are part of the project report.

## 3. Running the tests

```bash
pip install pytest coverage
python -m pytest tests/ -v                       # all tests
python -m pytest tests/test_auth.py -v           # one file
python -m pytest tests/ -v -k forgot             # tests whose name contains "forgot"
python -m coverage run -m pytest tests/          # with coverage measurement
python -m coverage report -m --include=app.py    # "Missing" lists untested lines
```

## 4. Test helpers

Defined in `tests/test_crud.py` (and `count_hash_checks` in `tests/test_auth.py`).

| Helper | Purpose |
|---|---|
| `app` (fixture) | The Flask app with a fresh, empty temporary database and upload folder |
| `doc_a`, `doc_b` (fixtures) | Test clients logged in as two different doctors |
| `logged_in_client(app, doctor_id)` | Test client with a fresh session (doctor, CSRF token, `login_at` and `last_seen`), as after a real sign-in |
| `anon_client(app)` | Test client that is not logged in but has a CSRF token |
| `make_doctor(app, name)` | Inserts a confirmed doctor (`<name>@test.de`, password `x`) |
| `create_patient(client, **changes)` | Submits the new-patient form: a valid patient with the given fields changed |
| `edit(client, pid, **changes)` | Submits the edit form like a browser (empty file field if no image) |
| `rows(app, sql)` | Runs SQL on the test database and returns the rows |
| `image_files(app)`, `image_of(app, pid)` | Files in the upload folder; image name stored for a patient |
| `count_hash_checks(monkeypatch)` | Spy that records every call of `check_password_hash` |
| `clock` (fixture, `tests/test_auth.py`) | Fake clock for the session time limits: replaces `epoch()`, moved with `clock.now += ...` |
| `PNG`, `VALID`, `CSRF` | A 1x1 test image, a complete valid patient, the test CSRF token |

## 5. Automated tests

Each table lists the idea of the test and the technique it uses (section 2).

### 5.1 Patient CRUD (`tests/test_crud.py`)

**Create**

| Test | Idea | Technique |
|---|---|---|
| `test_create_saves_all_fields` | All field types, including checkboxes and the image file, are stored correctly | Integration, all storage places |
| `test_create_rejects_invalid_input` (7 cases) | Nothing is stored for an empty first name, a future, wrongly formatted or missing date of birth, an invalid sex, blood pressure 999, a non-numeric weight | Parametrised, equivalence partitioning, negative |
| `test_create_ignores_unknown_checkbox_values` | Values not offered in the form are dropped | Negative |
| `test_create_without_csrf_is_blocked` | A POST without CSRF token returns 400 and stores nothing | Security |
| `test_create_requires_login` | The form redirects to login when not logged in | Security |
| `test_create_invalid_with_image_leaves_no_file` | A rejected form leaves no orphan image file | Regression (bug 2) |
| `test_create_image_too_large_rejected` | An image over 5 MB returns 413 and stores nothing | Boundary value |

**Read**

| Test | Idea | Technique |
|---|---|---|
| `test_list_and_view_own_patient` | The patient appears in the list and the detail page loads | Integration |
| `test_search` | Search finds matching patients only | Integration |
| `test_other_doctor_cannot_read` | Another doctor gets 404 for the record and the image and does not see it in the list | Security (access control) |

**Update**

| Test | Idea | Technique |
|---|---|---|
| `test_update_changes_row` | An edit changes the database row | Integration |
| `test_other_doctor_cannot_update` | Another doctor gets 404 and nothing changes | Security (access control) |

**Image handling**

| Test | Idea | Technique |
|---|---|---|
| `test_A_failed_edit_keeps_old_image` | New image and invalid form: the old image stays in the database and on disk | Regression (bug 1) |
| `test_A_failed_edit_leaves_no_orphan_file` | New image and invalid form: the new upload is removed again | Regression (bug 1) |
| `test_B_replace_image_deletes_old_file` | New image and valid form: the old file is deleted, the new one is served | Guard for the fix |
| `test_C1_remove_image_with_error_keeps_image` | "Remove image" and invalid form: the image is kept | Regression (bug 1) |
| `test_C2_remove_image_deletes_file` | "Remove image" and valid form: database entry and file are removed | Integration |
| `test_edit_without_new_image_keeps_image` | An edit without touching the image leaves it unchanged | Integration |
| `test_replace_image_when_old_file_missing` | The old file is already missing on disk: no crash, new image saved | Robustness |
| `test_edit_without_image_field_does_not_crash` | An edit with "Remove image" and no image field at all (as a script or modified form could send) is saved instead of crashing | Regression (bug 8), negative |
| `test_create_with_wrong_image_type_shows_error` | A text file as image: the form comes back with the message and nothing is saved | Negative, regression (bug 13) |
| `test_edit_with_wrong_image_type_keeps_old_image` | A text file as image when editing: message shown and the patient keeps the old image | Negative, regression (bug 13) |

**Image content**

The tests use minimal byte sequences with the correct start bytes ("magic number") of each format, and an
HTML text named `photo.png` as the fake.

| Test | Idea | Technique |
|---|---|---|
| `test_create_with_fake_png_shows_error` | An HTML file named `photo.png`: message under the field, no record, no file in the upload folder | Security, negative, regression (bug 23) |
| `test_edit_with_fake_png_keeps_old_image` | The same when editing: the old image stays, the fake is not stored | Security, negative, regression (bug 23) |
| `test_real_image_is_saved_with_ending_of_its_content` (5 cases) | PNG, JPG, GIF and WEBP are accepted; a JPEG named `.png` is stored as `.jpg` | Parametrised, equivalence partitioning, guard against over-correction |

**Delete**

| Test | Idea | Technique |
|---|---|---|
| `test_delete_removes_row_and_image` | Row and image file are deleted | Integration |
| `test_delete_needs_post` | A GET request, e.g. a link, cannot delete (405) | Security |
| `test_other_doctor_cannot_delete` | Another doctor gets 404 and nothing is deleted | Security (access control) |
| `test_delete_patient_when_image_file_missing` | No crash if the image file is already missing | Robustness |
| `test_failed_delete_keeps_image` | If the database delete fails, the record and its image both stay. A trigger in the test database makes the delete fail for real | Fault injection, regression (bug 10) |

**Unit tests**

| Test | Idea | Technique |
|---|---|---|
| `test_age_invalid_date_returns_none` | `age()` returns `None` for an invalid date and the correct age for a valid one | Unit |

### 5.2 Authentication and account security (`tests/test_auth.py`)

| Test | Idea | Technique |
|---|---|---|
| `test_login_wrong_password` | Wrong password: login page again, message shown, not logged in | Negative |
| `test_register_username_different_case_rejected` | `DrA` cannot register when `dra` exists | Regression (bug 3) |
| `test_login_username_any_case` | A doctor registered as `dra` can log in as `DRA` | Regression (bug 4) |
| `test_forgot_same_message_for_known_and_unknown_email` | Registered and unknown addresses get the same message | Security, stub (`send_mail`), regression (bug 5) |
| `test_forgot_demo_link_hidden_for_remote_request` | In demo mode, a browser on another computer sees no reset link | Security, environment simulation, regression (bug 6) |
| `test_forgot_demo_link_shown_for_local_request` | In demo mode, the local browser still sees the link | Guard for the fix |
| `test_register_demo_link_hidden_for_remote_request` | In demo mode, a remote browser sees no confirmation link | Security, environment simulation |
| `test_unconfirmed_account_wrong_password_gets_generic_message` | An unconfirmed account with a wrong password gets the same message as an unknown user | Security, negative control |
| `test_login_unknown_user_still_checks_a_password_hash` | The password hash check runs for an unknown user | Security, spy, cause instead of symptom, regression (bug 7) |
| `test_login_existing_user_checks_password_hash_once` | The check runs exactly once for an existing user, not twice | Guard against over-correction |
| `test_dummy_hash_uses_same_method_as_real_hashes` | The dummy hash uses the same algorithm and cost as real hashes | Security |
| `test_rate_limiting_login` | The sixth failed login within a minute is refused (429, "Too many attempts") | Security (brute force) |
| `test_rate_limiting_forgot` | The sixth forgot-password request within a minute is refused | Security (abuse of the email function) |
| `test_opening_login_and_forgot_pages_is_not_limited` | Opening the login and forgot-password pages ten times is never refused; only submitted attempts (POST) count | Guard against over-correction, regression (bug 15) |
| `test_register_same_message_for_new_and_existing_email` | A new and an already registered email get identical messages, and no second account is created. Sent "from another computer", as an attacker would, so no demo link is shown | Security, environment simulation, regression (bug 16) |
| `test_reset_logs_out_session_without_version` | A session from before the `session_version` update is also logged out after a password reset | Security, regression (bug 17) |
| `test_session_stays_open_within_idle_limit` | 29 minutes without activity: still signed in | Boundary value, fake clock, guard against over-correction |
| `test_session_ends_after_idle_limit` | 31 minutes without activity: login page with "Your session has expired" | Boundary value, fake clock, security |
| `test_activity_keeps_the_session_open` | A request every 20 minutes for 2 hours keeps the session open | Fake clock, guard against over-correction |
| `test_session_ends_after_absolute_limit_even_when_active` | Even when active, the session ends 12 hours after signing in | Fake clock, security |
| `test_session_without_login_time_is_not_accepted` | A session without login times (from before the change) is not accepted | Security, negative |
| `test_secret_key_from_environment_is_used` | A set `SECRET_KEY` is used unchanged | Positive, fake environment |
| `test_secret_key_is_random_when_not_set` | Without the variable: a long key, not the public text, different at every start | Security, fake environment |
| `test_app_does_not_use_the_public_default_secret_key` | The running app does not use `dev-only-change-me` | Security, regression |
| `test_real_email_mode_does_not_print_the_link` | With an SMTP server configured, the console shows neither the reset link nor the email body | Security, fake object (`FakeSMTP`), output capture (`capsys`), regression (bug 20) |
| `test_demo_mode_still_prints_the_link` | Without SMTP, the console still shows the full email with the link | Guard against over-correction, output capture |
| `test_register_existing_email_still_computes_a_password_hash` | Registering with an existing email also computes one password hash, so both paths take the same time | Security, spy, cause instead of symptom, regression (bug 24) |
| `test_register_new_email_computes_password_hash_once` | A new email computes exactly one hash, not two | Guard against over-correction, spy |
| `test_login_next_to_other_site_goes_to_patient_list` (5 cases) | `?next=` with a double slash, a full URL, a tab, a newline or a backslash leads to the patient list after login | Parametrised, security (open redirect), regression (bug 21) |
| `test_login_next_to_own_page_is_kept` (2 cases) | `?next=/sus` and `?next=/patients?q=Mueller` are kept | Guard against over-correction |

### 5.3 Patient data validation (`tests/test_validation.py`)

**Why.** Clinical decisions are made from the record, so a wrong value is worse than a missing one.
Validation must reject values that are impossible (typos, swapped fields, nonsense) but accept values
that are abnormal yet real. A blood pressure of 230/130 is a hypertensive emergency, not an error;
if the form refused it, the doctor could only save nothing or a false value. Clinical systems
therefore separate hard limits (value cannot exist: not saved, error shown) from soft warnings
(value is critical: saved and highlighted; planned, see section 9).

**Where.** SQLite does not enforce column types (it stored `'heavy'` as a weight in a direct insert,
see 6.5), and `?` placeholders only prevent SQL injection, not wrong values. The server-side checks in
`parse_patient_form()` and `validate_num()` are therefore the authoritative validation. The browser checks
the vital signs as well (`type="number"`, `min`, `max`, `step`), with the same limits: both read them from
`VITAL_LIMITS` in `app.py`, so they cannot drift apart. The browser check only helps honest users with an
immediate message; it can be bypassed, so the server check stays.

**Rules.**

| Field | Rule | Rejected | Accepted |
|---|---|---|---|
| First / last name | Required, max. 100 characters | empty, 101 characters | 100 characters |
| Date of birth | `YYYY-MM-DD`, from 1900-01-01 up to today | `05.05.1990`, `2900-01-01`, `1850-01-01` | `1900-01-01` |
| Gender | One of the radio options | `Robot` | `Female` |
| Billing status | One of the dropdown options (`open`, `paid`, `insurance`); if not sent, the default `open` | `free` | `paid`, not sent |
| Phone | Optional, max. 30, only digits, spaces and `+ ( ) / -` | `call me maybe` | `+49 (991) 3615-0` |
| Insurance number | Optional, max. 30 (no KVNR pattern: patients may be insured abroad) | 31 characters | `A123456780` |
| Weight / height | Decimal, 0.3–500 kg / 20–260 cm, comma allowed | `abc`, `nan`, `inf`, `900` | `72,5` |
| Systolic / diastolic BP | Whole numbers, 40–300 / 20–200 | `120.9`, `999` | `230` / `130` |
| Blood pressure pair | Both values or neither; systolic higher than diastolic | `100/120`, `120/120`, one value only | `230/130`, both empty |
| Heart rate | Whole number, 20–300 | `72.5`, `10` | `72` |
| Medical history, medications, lab results, billing info | Max. 2000 characters | 2001 | 2000 |
| Image caption | Max. 200 characters | 201 | 200 |

Ranges are hard limits for physically impossible values, deliberately wider than normal values.
Two technical gaps were closed: `float("nan")` passed every range check because all comparisons with
`nan` are false (now rejected with `math.isfinite()`), and `int(float("72.5"))` silently stored 72
(decimals in whole-number fields are now rejected).

**Tests.** Written test-first: 18 cases failed against the old code, all pass after the fix. The billing status
case (bug 11) was added later the same way: `billing-unknown` failed first, then passed.

| Test | Idea | Technique |
|---|---|---|
| `test_implausible_or_too_long_is_rejected` (20 cases) | Every rejected example above stores nothing | Parametrised, equivalence partitioning, boundary values (limit + 1), negative, regression (bugs 9 and 11) |
| `test_plausible_boundary_values_are_accepted` (12 cases) | Values exactly at each limit, abnormal but real values, and a missing billing status (default `open`) are still saved | Boundary values (exact limit), guard against over-correction |
| `test_all_invalid_vital_signs_are_reported` | Two wrong vital signs (weight 900, heart rate 72.5) produce two error messages, each naming its field | Negative, regression (bug 12) |
| `test_typed_vital_signs_are_kept_after_an_error` | After an error, every typed vital sign is shown again: the wrong one so it can be corrected, the correct ones so they need not be retyped | Regression (bug 12) |
| `test_vital_field_has_browser_limits` (5 cases) | Every vital sign field is `type="number"` with `min` and `max` equal to `VITAL_LIMITS`, the limits the server uses | Parametrised, consistency between browser and server |
| `test_whole_number_fields_use_step_1` (3 cases) | Blood pressure and heart rate accept whole numbers only (`step="1"`), as on the server | Parametrised |
| `test_decimal_fields_accept_any_decimals` (2 cases) | Weight and height use `step="any"`, so a stored value such as 72.55 never blocks saving an unrelated edit | Parametrised, guard against over-correction |
| `test_vital_fields_have_a_browser_message` | Every vital sign has a message ("Enter a value between ...") that appears when the browser check fails | Usability |

Every case has a readable id (for example `sys-below-dia`), so a failure names the broken rule.
Each vital sign is checked on its own (`validate_num()` with the limits in `VITAL_LIMITS`): every wrong value
is reported with the field name, and the typed values stay in the form.
The browser-limit tests were written first: all 11 failed before the change, all pass after it.
Testing both sides of each limit shows the limit is exactly where the rule says; the accepted cases
ensure validation never blocks real clinical data.

### 5.4 Original end-to-end script (`tests/test_ehr.py`)

Runs one complete flow: login required, registration, weak password rejected, login blocked until
confirmed, confirmation, create / view / update / search patient, image upload and wrong file type,
access control between two doctors, forgot password, a check that the password reset ends the old session,
sign-in again, SUS score calculation (scores 100 and 0 give mean 50), delete.

It is a plain script, not written as pytest functions. Run it with `python tests/test_ehr.py`; it must print
`ALL TESTS PASSED`. pytest also runs it while collecting the test files, because the file name starts with
`test_`: a failing step stops the whole pytest run with a collection error.

PR #17 renamed the file to `manual_test_ehr.py`, so pytest no longer ran it, and it hid a real crash (bug 13).
PR #20 restored the name.

### 5.5 Messages under the field (`tests/test_inline_errors.py`)

Checks that every field error is printed **directly under its own field** and **not** in a red banner at
the top (see `docs/FIXES.md`, section 2). Each test checks four things: the message text, its placement
(helper `under(html, field_id, message)` looks at what comes right after the field), that no
`alert-danger` banner exists, and that nothing was saved.

| Group | Tests | What is checked |
|---|---|---|
| Register | 5 parametrised + 2 | each field, taken username, input kept but passwords never sent back |
| Login | 3 | wrong password under the password box, unconfirmed account under the username box, rate limit above the button |
| Forgot / reset | 2 | rate limit under the email box, both password errors at once |
| Survey | 1 | each open question marked, given answers kept |
| Patient form | 13 parametrised + 4 | each field, blood pressure message under the empty box, sex, billing status, one message per bad field |
| Image type | 2 | bug 13: message instead of HTTP 500, old image kept on edit |
| Fresh pages | 5 | a page without an error contains no error markup |

The login and forgot routes are rate limited per IP and username/email, so each test uses its own username
or email, and the page-view test calls `ehr.limiter.reset()`.

### 5.6 Registration email format (`tests/test_register_email.py`)

Added with issue #8. The browser checks the email first (`type="email"`, a `pattern` and `static/js/app.js`);
these tests cover the server-side check, which must still work when the browser check is skipped.

| Test | Idea | Technique |
|---|---|---|
| `test_bad_email_rejected_with_inline_message` (5 cases) | Missing `@`, missing domain dot, a space, a double `@` and an empty field are rejected with the message under the email field, and no account is created | Parametrised, equivalence partitioning, negative |
| `test_bad_email_keeps_other_input_but_not_passwords` | After the error, the username is kept, but the passwords are never sent back to the browser | Security (no password echo) |
| `test_valid_email_registers` | A valid address creates the account | Positive |
| `test_register_page_has_browser_validation_hooks` | The page contains the browser-validation hooks with the same rule as the server, and no error before submitting | Static check of the HTML |

### 5.7 HTML structure of the pages (`tests/test_pages.py`)

Loads every page and checks the HTML with Python's `html.parser`: no unclosed or wrongly nested tags, no
duplicate `id`, no `<label for>` that points to a missing field, and patient names are escaped.

| Test | Idea | Technique |
|---|---|---|
| `test_public_pages_are_clean` (per public page) | Home, info, about, register, login, forgot password and the SUS pages are well-formed | Parametrised, static check |
| `test_logged_in_pages_are_clean` | The pages for a signed-in doctor (patient list, form, record) are well-formed | Static check |
| `test_patient_name_is_escaped` | A name containing HTML is shown as text, not executed | Security (cross-site scripting) |

### 5.8 Suggested password (`tests/test_password_suggestion.py`)

Added with PR #32. The suggestion is random, so each test checks 500 suggestions instead of one.

| Test | Idea | Technique |
|---|---|---|
| `test_suggestion_has_14_characters` | Every suggestion has exactly 14 characters | Repeated sampling |
| `test_suggestion_has_all_character_types` | Lower case, upper case, digit and symbol in every suggestion | Repeated sampling |
| `test_suggestion_is_accepted_by_the_password_rules` | `password_problems()` finds nothing to complain about | Consistency between two functions |
| `test_suggestion_is_random_not_from_a_word_list` | 500 suggestions, no repeats, none in the old `Word-Word-` pattern | Security, regression (bug 22) |
| `test_suggestion_has_no_characters_that_break_html` | No `"`, `'`, `<`, `>`, backslash or space, which could break the field in the page | Robustness |

## 6. Manual tests

### 6.1 Real email delivery (SMTP)

Gmail, `smtp.gmail.com`, port 587, STARTTLS, app password.

| Test case | Input | Expected result | Result |
|---|---|---|---|
| Registration sends a confirmation email | new doctor, `ehr.team.thd+doc4@gmail.com` | email received; link confirms the account; login works | Pass |
| Reset email for a registered address | forgot password, same address | neutral message; email received; new password works | Pass |
| No email for an unknown address | forgot password, `nobody@example.com` | identical neutral message; no email sent | Pass |
| Sent log | team account, Sent folder | only the two expected emails | Pass |

### 6.2 Reproduction of bug 1 (browser and debug output)

Edit a patient with an image, choose a new image, enter systolic blood pressure 999, save.
Observed: the form showed the error, but afterwards the patient's image returned 404. Debug output showed
"saved new image", then "removed old image", then the validation error, which identified the root cause.

### 6.3 Reproduction of bug 8 (browser developer tools)

Browsers always send the image field, so this bug cannot be triggered through the normal form.
It was reproduced by removing the field with the developer tools, as an attacker or a script could:

1. Open the edit page of a patient that has an image and tick "Remove the current image".
2. Open the developer tools (F12), go to the Console tab and remove the upload field with
   `document.getElementById("image").remove()`. Check that the checkbox is still ticked:
   `document.getElementById("rm").checked` must return `true`.
3. Save the form.

| Code | Result |
|---|---|
| Before the fix | Verified by the automated test: `AttributeError: 'NoneType' object has no attribute 'filename'` (500) |
| After the fix | Verified manually: "Patient record updated."; the image is removed; server log shows 302 |

### 6.4 Timing measurement (bug 7)

Median of five login attempts with a wrong password: existing user 63.7 ms vs. unknown user 0.9 ms before the
fix; 57.6 ms vs. 58.0 ms after the fix.

### 6.5 Stored data types and plausibility (bug 9)

SQLite does not enforce column types, so the stored data was checked directly.

1. Type per column: `SELECT typeof(<column>) FROM patients` for every column. Result: numeric
   columns contain only `real`, `integer` or `null`; text columns only `text`.
2. Direct insert of wrong types into a test database (`'heavy'` as weight, `'high'` as systolic
   blood pressure). Result: SQLite stored them, which confirmed that only the server-side
   validation protects the data.
3. Plausibility query for invalid dates, out-of-range vital signs and systolic below diastolic:

   ```sql
   SELECT id FROM patients
   WHERE date(dob) IS NOT dob
      OR weight_kg NOT BETWEEN 0.3 AND 500 OR height_cm NOT BETWEEN 20 AND 260
      OR heart_rate NOT BETWEEN 20 AND 300 OR bp_sys < bp_dia;
   ```

   Result: no rows.

### 6.6 Orphan image check (bug 10)

A patient's image is deleted right after the database row (section 7, bug 10). If deleting the file
fails (locked or missing file), the record is still deleted and the file stays as an orphan. This check
lists files in `uploads/` that no patient row points to:

```powershell
python -c "import os, sqlite3; used={r[0] for r in sqlite3.connect('ehr.db').execute('SELECT image_file FROM patients WHERE image_file IS NOT NULL')}; print([f for f in os.listdir('uploads') if f not in used] or 'no orphans')"
```

Result before the demo: `no orphans` (run it and record the result). A production system would run this
cleanup automatically, e.g. nightly.

### 6.7 Messages under the field (browser)

The automated tests cannot judge colours, scrolling or the date picker. Check by hand:

1. `/login`, wrong password: red box and message under the password field, no banner at the top.
2. `/patients/new`: heart rate `500`, phone `abc`, systolic `100` with diastolic empty, no sex selected,
   a `.php` file as image. Each message appears under its own field, the page scrolls to the first one,
   and a message disappears when its field is edited. Check the date of birth field as well (the date
   picker shows a copy of the field, which must turn red and normal again).
3. `/sus`: leave questions 4 and 9 empty. Only those two get a red frame and a message, the other answers
   stay selected.

### 6.8 Browser limits for vital signs

1. `/patients/new`: weight `900`, heart rate `10`, systolic `72.5`. Click **Save**: each field turns red with
   "Enter a value between ...", and the form is not sent.
2. Weight `72.55` and height `170`: accepted (any decimals).
3. Edit an existing patient and change only the phone number: saving works (the stored values do not block).

### 6.9 Session time limits

The automatic tests use a fake clock. To see the real behaviour without waiting 30 minutes:

1. In `app.py`, set `SESSION_IDLE_SECONDS = 60` for the test (one minute) and restart the app.
2. Sign in, wait just over one minute, then click any link: the login page shows
   "Your session has expired. Please sign in again."
3. Sign in again and click a link every 30 seconds for a few minutes: the session stays open.
4. Set the value back to `30 * 60` and restart the app.

### 6.10 Secret key: forged cookie and restarts

1. **Forged cookie (attack simulation).** Create a cookie signed with the public key:

   ```powershell
   @'
   from flask import Flask
   from flask.sessions import SecureCookieSessionInterface
   attacker = Flask("attacker")
   attacker.secret_key = "dev-only-change-me"
   signer = SecureCookieSessionInterface().get_signing_serializer(attacker)
   print(signer.dumps({"doctor_id": 1, "session_version": 0}))
   '@ | python -
   ```

   Without signing in, set the browser cookie `session` to the printed value (developer tools, Application,
   Cookies) and open `/patients`. Old code: the patient list of doctor 1 opens. Fixed code: the login page opens.
2. **Restart without `SECRET_KEY`:** sign in, restart the app, reload: the login page opens (new key).
3. **Restart with `SECRET_KEY` set** in the terminal: sign in, restart in the same terminal, reload: still signed in.

### 6.11 Email output in the server console

| Step | Demo mode | Real email mode |
|---|---|---|
| Start | new terminal, `python app.py` | `. .\mail-settings.ps1`, then `python app.py` |
| Action | Forgot password with a registered email | same |
| Terminal | full email: `=== MAIL to ... :: Reset your EHR password`, the link, `===========` | only `Mail sent: Reset your EHR password`; no address, no link |
| Browser | blue demo box with the link | neutral message, no box |
| Result | link works, new password set | email arrives in the inbox, link works |

Result: Pass in both modes.

### 6.12 Redirect after login (open redirect)

`example.com` is a domain reserved for tests, so nothing harmful is opened. Use a new private window
(Ctrl+Shift+N) for each step, so you are signed out.

| Address | Before the fix (main up to #30) | After the fix |
|---|---|---|
| `http://127.0.0.1:5000/login?next=/%09/example.com` | after signing in: example.com opens | patient list |
| `http://127.0.0.1:5000/login?next=/%0A/example.com` | after signing in: error 500 | patient list |
| `http://127.0.0.1:5000/login?next=//example.com` | patient list (already blocked) | patient list |
| `http://127.0.0.1:5000/patients/new` (signed out) | login page, then the form | login page, then the form |

Developer tools (F12, Network, the `login` request with status 302) show the target in the `Location` header.
More than 5 sign-ins per minute are refused by the rate limit.

Result: Pass.

### 6.13 Upload of a renamed file

1. Create a text file `fake.png` with the content `<html>hello</html>`.
2. Upload it as the image of a new patient: the message "The file is not a valid PNG, JPG, GIF or WEBP image."
   appears under the field, and no patient is created.
3. Edit a patient with an image and upload `fake.png`: same message, the old image stays.
4. Upload a real photo: it is saved and shown.

Result: Pass.

## 7. Bugs found and fixed

| # | Bug | Root cause | Found by | Test(s) | Pull request |
|---|---|---|---|---|---|
| 1 | A failed edit deleted the patient's image; "Remove image" with an invalid form also deleted it | File deleted before the form was validated | Code review, debugging | `test_A_*`, `test_C1_*` | #1 |
| 2 | A failed create left the upload as an orphan file | Same pattern as bug 1 in `patient_create` | Probe test | `test_create_invalid_with_image_leaves_no_file` | #2 |
| 3 | `dra` and `DrA` could register as different doctors | Case-sensitive username comparison | Security review | `test_register_username_different_case_rejected` | #3 |
| 4 | Login compared usernames case-sensitively | Same pattern as bug 3 in `login` | Pattern search after bug 3 | `test_login_username_any_case` | #4 |
| 5 | Forgot password revealed registered emails | Different message for each branch | Security review | `test_forgot_same_message_for_known_and_unknown_email` | #5 |
| 6 | Demo mode showed links to any browser | No check of the requesting computer | Security review | `test_*_demo_link_*` | #6 |
| 7 | Login time revealed existing usernames | Short-circuit `or` skipped the hash check | Security review, measurement | `test_login_*_hash*`, `test_dummy_hash_*` | #10 |
| 8 | Editing a patient without an image field crashed (500) | `.filename` called on `None` when the field is missing | Probe test, code review | `test_edit_without_image_field_does_not_crash` | #10 |
| 9 | Implausible values were saved: systolic below diastolic, half a blood pressure reading, birth year 1850, `nan` as weight, unlimited text length; decimals in whole-number fields were silently cut (72.5 stored as 72) | Validation checked only type and range of single fields; `float("nan")` passes every comparison; `int()` truncates | Field-by-field review, direct SQL type check | `test_implausible_or_too_long_is_rejected`, `test_plausible_boundary_values_are_accepted` | #10 |
| 10 | Deleting a patient removed the image before the database row; if the database delete failed, the record stayed without its image (permanent loss) | File deleted first, although only the database can roll back | Code review | `test_failed_delete_keeps_image` | #10 |
| 11 | An unknown billing status (only possible with a manipulated form) was silently replaced by `open` and saved, instead of being rejected | The check corrected the value instead of reporting an error | Field-by-field review | `billing-unknown`, `billing-paid`, `billing-empty` | #11 |
| 12 | With several wrong vital signs, only the first was reported, without naming the field, and the vital signs typed after it disappeared from the form | One `try` block around all five vital signs: the first error skipped the rest | Code review | `test_all_invalid_vital_signs_are_reported`, `test_typed_vital_signs_are_kept_after_an_error` | #11 |
| 13 | A rejected image type (for example `evil.php`) crashed create and edit with HTTP 500 instead of showing a message | `parse_patient_form` returned without the key `image_file` in that branch | `tests/manual_test_ehr.py` crashed at this step | `test_create_with_wrong_image_type_*`, `test_edit_with_wrong_image_type_*` | this change |
| 14 | Field errors were shown as banners at the top of the page, far from the field (and twice on the registration page) | Errors were passed with `flash()`, not to the template | Usability review | `tests/test_inline_errors.py` | this change |
| 15 | Opening the login or forgot-password page six times within a minute was refused as "Too many attempts" | The rate limit applied to every request, not only to submitted attempts | Code review of PR #17 | `test_opening_login_and_forgot_pages_is_not_limited` | #20 |
| 16 | Registration still revealed whether an email is registered: "An email was sent to ..." for a new email, "Check your inbox to confirm your account" for an existing one | Different messages in the two branches | Code review of PR #17 | `test_register_same_message_for_new_and_existing_email` | #20 |
| 17 | Sessions created before the `session_version` update were not logged out by a password reset | The check was skipped when the session had no `session_version` | Code review | `test_reset_logs_out_session_without_version` | #20 |
| 18 | The end-to-end script was not run by pytest and hid bug 13 | Renamed to `manual_test_ehr.py` in PR #17 | Code review of PR #17 | `tests/test_ehr.py` | #20 |
| 19 | The session cookie was signed with the public key `dev-only-change-me` when `SECRET_KEY` was not set, so anyone could forge a session and sign in as any doctor without a password | Default value written in the code | Code review | `test_secret_key_*`, `test_app_does_not_use_the_public_default_secret_key`, manual test 6.10 | #27 |
| 20 | In real email mode, every confirmation and reset link was also printed to the server console, so anyone who could see the console or its logs could take over an account | The full email was printed at the start of `send_mail()`, before the mode was checked | Code review | `test_real_email_mode_does_not_print_the_link`, `test_demo_mode_still_prints_the_link`, manual test 6.11 | #28 |
| 21 | `?next=/%09/evil.example` sent the doctor to another website after login (open redirect, usable for phishing); `?next=/%0A/...` crashed the login with HTTP 500 | The check saw the tab and approved the value; the tab was removed afterwards, leaving `//evil.example` | Testing the backslash case of finding 8 (`FIXES.md`) | `test_login_next_*`, manual test 6.12 | #31 |
| 22 | The suggested password had only 90,720 possible values (two words from a list of 12, a number, a symbol) | Fixed pattern instead of random characters | Code review | `tests/test_password_suggestion.py` | #32 |
| 23 | An HTML file renamed to `photo.png` was accepted and stored as an image | Only the file ending was checked, and it is chosen by the uploader | Security review before the ethical hacking test | `test_*_fake_png_*`, `test_real_image_is_saved_with_ending_of_its_content`, manual test 6.13 | #33 |
| 24 | Registering with an existing email answered about 60 ms faster than with a new one, revealing registered emails | Only the new-email path computed the password hash | Code review (open point in `SECURITY.md` 3.4) | `test_register_*_password_hash*` | #33 |
| 25 | `requirements.txt` allowed any version of Flask-Limiter and any future Flask; a new major version could break rate limiting without a code change | No version bounds | Code review | `pip install -r requirements.txt` and full test suite with the tested versions | #33 |

Bugs 2 and 4 were found by searching for the same pattern as an earlier bug elsewhere in the code.
This is a standard practice after any fix: a cause found once often exists in similar code.

### 7.1 Bug report: bug 8 (crash when editing without an image field)

| Field | Content |
|---|---|
| **Summary** | Editing a patient returns 500 Internal Server Error when the request contains no image field. |
| **Component** | `patient_edit()` in `app.py` |
| **Severity** | Low: no data is changed or disclosed. Only the logged-in doctor can trigger it for their own patient (login, owner check and CSRF token are required). |
| **Steps to reproduce** | See section 6.3 (browser developer tools), or send a POST request to `/patients/<id>/edit` with `remove_image=1` and no `image` field. |
| **Expected result** | The form is processed normally: the image is removed and the user is redirected. |
| **Actual result** | `AttributeError: 'NoneType' object has no attribute 'filename'`; the server answers 500. |
| **Root cause** | `request.files.get("image", None).filename` assumes the field always exists. `get()` returns `None` when it is missing, and `None` has no attribute `filename`. The condition was also duplicated and nested after an earlier edit. |
| **Fix** | Read the file once (`new_file = request.files.get("image")`) and check `new_file and new_file.filename`; the `and` stops before `.filename` when there is no file. Duplicate condition removed. |
| **Verification** | `test_edit_without_image_field_does_not_crash`: red before the fix (AttributeError), green after; full suite passes. Manual reproduction (6.3) shows 500 before and success after. |
| **Why earlier tests missed it** | Every earlier test and manual test sent an image field, like a browser does. The `edit()` test helper adds an empty field on purpose, so the case without the field was never exercised. |
| **Lesson** | The server must not rely on what a normal browser sends; any request can be modified. Tests should include requests that a browser would never send. |

### 7.2 Suspicions checked and not confirmed

| Suspicion | Result | Test |
|---|---|---|
| Login of an unconfirmed account reveals that the account exists | The hint appears only after a correct password; no change needed | `test_unconfirmed_account_wrong_password_gets_generic_message` |

Details of the security fixes: [`SECURITY.md`](SECURITY.md).

## 8. Coverage

Statement coverage of `app.py`:

| Stage | Coverage |
|---|---|
| Before additional tests | 89% |
| After CRUD edge-case tests | 91% |
| After authentication tests | 92% |
| After the fixes up to PR #20 and the browser limits | 95% |

Intentionally not covered: sending through a real SMTP server (tested manually, section 6.1), `app.run()`,
and two cleanup branches that cannot occur in practice. Response times are not measured in automated tests
(section 2.8).

## 9. Limitations

- Tests run against SQLite and the Flask test client, not a production server or a real browser engine.
- No automated browser tests (e.g. Selenium or Playwright); the user interface is tested manually.
- No load or performance tests.
- Rate limiting: the limit (5 POST requests per minute) and that page views are not counted are tested. The counters
  are kept in memory for the whole test run, so tests use their own usernames or call `ehr.limiter.reset()`.
- Sending emails in a background thread (forgot password, registration) is not covered by an automated test.
- Most tests send requests the way a browser does; unusual requests (missing fields, modified forms)
  are covered only where a bug was found (bug 8).
- Real email delivery is tested manually only.
- Patient data: abnormal values are not yet highlighted (soft warning); the database has no `CHECK`
  constraints; the text fields have no `maxlength` in the browser (only the server limits them); image content
  is checked only by its first bytes, and images are not re-encoded.

## 10. References

- EU GDPR (Regulation 2016/679), Articles 9 and 32: https://gdpr-info.eu/
- IEC 62304, Medical device software - Software life cycle processes
- OWASP Web Security Testing Guide: https://owasp.org/www-project-web-security-testing-guide/
- pytest documentation, monkeypatch: https://docs.pytest.org/en/stable/how-to/monkeypatch.html
- coverage.py: https://coverage.readthedocs.io/
- OWASP File Upload Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
- OWASP Unvalidated Redirects and Forwards Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Unvalidated_Redirects_and_Forwards_Cheat_Sheet.html

# Testing documentation

This document describes how the EHR application is tested: the test strategy, how to run the tests,
what every automated test checks, the manual tests, and the bugs that the tests found.

## 1. Strategy

| Level | What is tested | Tools | Where |
|---|---|---|---|
| Unit tests | Single functions without database or web request (e.g. `age()`) | pytest | `tests/test_crud.py` (section UNIT TESTS) |
| Integration tests | Routes end to end: request, validation, database, files, response | pytest + Flask test client | `tests/test_crud.py`, `tests/test_auth.py` |
| End-to-end script | The original full user flow | plain Python script | `tests/test_ehr.py` |
| Manual tests | Real email via SMTP, user interface in the browser | browser, Gmail | section 5 |
| Usability | System Usability Scale questionnaire | /sus | project report |

### Principles

- **Isolation:** every test gets a fresh temporary database and upload folder (fixture `app`).
  The real `ehr.db` and `uploads/` are never touched.
- **Arrange, Act, Assert:** each test prepares a situation, performs one action, and checks the result.
- **Check both storage places:** tests that involve images check the database row and the file on disk.
- **One change per test:** a test sends a valid patient and changes only the field under test,
  so a rejection can only have one cause.
- **Red, then green:** for every bug, a test was written first and shown to fail on the old code,
  then the code was fixed and the test passed.
- **No real email in automated tests:** `send_mail()` is replaced with `monkeypatch` where needed;
  real SMTP is tested manually.

## 2. Running the tests

```bash
pip install pytest coverage
python -m pytest tests/ -v                       # all tests
python -m pytest tests/test_auth.py -v           # one file
python -m pytest tests/ -v -k forgot             # only tests whose name contains "forgot"
python -m coverage run -m pytest tests/          # with coverage measurement
python -m coverage report -m --include=app.py    # coverage report; "Missing" lists untested lines
```

## 3. Test helpers

Defined in `tests/test_crud.py` and imported by `tests/test_auth.py`.

| Helper | Purpose |
|---|---|
| `app` (fixture) | The Flask app with a fresh, empty temporary database and upload folder |
| `doc_a`, `doc_b` (fixtures) | Test clients logged in as two different doctors |
| `anon_client(app)` | Test client that is not logged in but has a CSRF token |
| `make_doctor(app, name)` | Inserts a confirmed doctor (`<name>@test.de`, password `x`) |
| `create_patient(client, **changes)` | Submits the new-patient form: a valid patient with the given fields changed |
| `edit(client, pid, **changes)` | Submits the edit form like a browser (empty file field if no image) |
| `rows(app, sql)` | Runs SQL on the test database and returns the rows |
| `image_files(app)`, `image_of(app, pid)` | Files in the upload folder; image name stored for a patient |
| `PNG`, `VALID`, `CSRF` | A 1x1 test image, a complete valid patient, the test CSRF token |

## 4. Automated tests

### 4.1 Patient CRUD (`tests/test_crud.py`)

**Create**

| Test | Checks |
|---|---|
| `test_create_saves_all_fields` | All field types are saved, including checkboxes and the image file |
| `test_create_rejects_invalid_input` (7 cases) | Nothing is saved for: empty first name, future date of birth, wrongly formatted date (`05.05.1990`), missing date of birth, invalid sex, blood pressure 999, non-numeric weight |
| `test_create_ignores_unknown_checkbox_values` | Checkbox values that are not offered in the form are dropped |
| `test_create_without_csrf_is_blocked` | A POST without CSRF token returns 400 and saves nothing |
| `test_create_requires_login` | The form redirects to login when not logged in |
| `test_create_invalid_with_image_leaves_no_file` | A rejected form with an image leaves no orphan file |
| `test_create_image_too_large_rejected` | An image over 5 MB returns 413 and saves nothing |

**Read**

| Test | Checks |
|---|---|
| `test_list_and_view_own_patient` | The patient appears in the list and the detail page loads |
| `test_search` | Search finds matching patients only |
| `test_other_doctor_cannot_read` | Another doctor gets 404 for the patient and the image and does not see it in the list |

**Update**

| Test | Checks |
|---|---|
| `test_update_changes_row` | An edit changes the database row |
| `test_other_doctor_cannot_update` | Another doctor gets 404 and the row is unchanged |

**Image handling** (bug fix, see section 6)

| Test | Situation | Checks |
|---|---|---|
| `test_A_failed_edit_keeps_old_image` | New image and invalid form | The old image is kept in the database and on disk |
| `test_A_failed_edit_leaves_no_orphan_file` | New image and invalid form | The new upload is removed again |
| `test_B_replace_image_deletes_old_file` | New image and valid form | The old file is deleted, the new one is shown |
| `test_C1_remove_image_with_error_keeps_image` | "Remove image" and invalid form | The image is kept |
| `test_C2_remove_image_deletes_file` | "Remove image" and valid form | Database entry and file are removed |
| `test_edit_without_new_image_keeps_image` | Edit without touching the image | Image unchanged |
| `test_replace_image_when_old_file_missing` | Old file already missing on disk | No crash; new image saved |

**Delete**

| Test | Checks |
|---|---|
| `test_delete_removes_row_and_image` | Row and image file are deleted |
| `test_delete_needs_post` | A GET request (e.g. a link) cannot delete (405) |
| `test_other_doctor_cannot_delete` | Another doctor gets 404 and nothing is deleted |
| `test_delete_patient_when_image_file_missing` | No crash if the image file is already missing |

**Unit tests**

| Test | Checks |
|---|---|
| `test_age_invalid_date_returns_none` | `age()` returns `None` for an invalid date and the correct age for a valid one |

### 4.2 Authentication (`tests/test_auth.py`)

| Test | Checks |
|---|---|
| `test_login_wrong_password` | Wrong password: login page shown again (200), message shown, not logged in |
| `test_register_username_different_case_rejected` | `DrA` cannot register when `dra` exists |
| `test_login_username_any_case` | A doctor registered as `dra` can log in as `DRA` |
| `test_forgot_same_message_for_known_and_unknown_email` | Registered and unknown emails get the same message (no user enumeration); `send_mail()` replaced with monkeypatch to simulate a working SMTP server |
| `test_forgot_demo_link_hidden_for_remote_request` | In demo mode, a browser on another computer sees no reset link |
| `test_forgot_demo_link_shown_for_local_request` | In demo mode, a browser on the same computer still sees the reset link |
| `test_register_demo_link_hidden_for_remote_request` | In demo mode, a browser on another computer sees no confirmation link |

Requests from another computer are simulated with `environ_base={"REMOTE_ADDR": "203.0.113.5"}`
(an address reserved for documentation).

### 4.3 Original end-to-end script (`tests/test_ehr.py`)

Runs one full flow in sequence: login required for patients, registration, weak password rejected,
login blocked until confirmed, confirmation, create / view / update / search patient, image upload and
rejection of a wrong file type, access control between two doctors, forgot password, SUS score
calculation (scores 100 and 0 give mean 50), delete.

## 5. Manual tests

### 5.1 Real email (SMTP)

Performed with Gmail (`smtp.gmail.com`, port 587, STARTTLS, app password).

| Test case | Input | Expected result | Result |
|---|---|---|---|
| Registration sends confirmation email | new doctor, `ehr.team.thd+doc4@gmail.com` | email received; link confirms the account; login works | Pass |
| Reset email for a registered address | forgot password, same address | neutral message; reset email received; new password works | Pass |
| No email for an unknown address | forgot password, `nobody@example.com` | identical neutral message; no email sent | Pass |
| Sent log | team account, Sent folder | only the two expected emails | Pass |

### 5.2 Image bug reproduction (browser)

Performed before the fix to confirm the bug (section 6, bug 1):
edit a patient with an image, choose a new image, enter systolic blood pressure 999, save.
The form showed the error, but the patient's image was broken (404) afterwards.
Debug output showed the old file being deleted before validation.

## 6. Bugs found and fixed

| # | Bug | Found by | Test(s) | Pull request |
|---|---|---|---|---|
| 1 | A failed edit deleted the patient's existing image; "Remove image" with an invalid form also deleted it | code review, debugging | `test_A_*`, `test_B_*`, `test_C1_*`, `test_C2_*` | #1 |
| 2 | A failed create left the uploaded image as an orphan file | probe test | `test_create_invalid_with_image_leaves_no_file` | #2 |
| 3 | `dra` and `DrA` could register as two different doctors | security review | `test_register_username_different_case_rejected` | #3 |
| 4 | Login compared usernames case-sensitively | follow-up to bug 3 | `test_login_username_any_case` | #4 |
| 5 | Forgot password revealed whether an email is registered (user enumeration) | security review | `test_forgot_same_message_for_known_and_unknown_email` | #5 |
| 6 | Demo mode showed confirmation and reset links to any browser | security review | `test_*_demo_link_*` | this branch |

Details of the security fixes: [`SECURITY.md`](SECURITY.md).

## 7. Coverage

Statement coverage of `app.py`, measured with `coverage`:

| Stage | Coverage |
|---|---|
| Before additional tests | 89% |
| After CRUD edge-case tests | 91% |
| After authentication tests | 92% |

Intentionally not covered: sending through a real SMTP server (tested manually), `app.run()`,
and two cleanup branches that cannot occur in practice (deleting a file that was saved a moment earlier).

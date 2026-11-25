# EHR – Application of Health Informatics (THD, Prof. Dr. Mouzhi Ge)

Electronic Health Record web application from a doctor's point of view.
Python + Flask + SQLite · HTML5, CSS3, Bootstrap 5.3 · flatpickr (date picker).

## Run

```bash
python -m venv venv
venv\Scripts\activate                # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python seed_demo.py                  # optional: demo doctor dr.demo / Demo-Pass-2026! + 3 fictional patients
python app.py                        # open http://127.0.0.1:5000
```

Bootstrap, Bootstrap Icons and flatpickr are stored in `static/vendor/`, so the app works offline.

## Tests

```bash
pip install pytest coverage
python -m pytest tests/ -v
python -m coverage run -m pytest tests/
python -m coverage report -m --include=app.py
```

| File | Covers |
|---|---|
| `tests/test_crud.py` | Patient create / read / update / delete, validation, image handling, access control, CSRF |
| `tests/test_auth.py` | Login, registration, forgot password |
| `tests/test_ehr.py` | Original end-to-end flow |

Full description of every test, the manual tests and the bugs they found: [`docs/TESTING.md`](docs/TESTING.md).

## Email

### How email is used

| Feature | Email sent | Purpose |
|---|---|---|
| Registration | Confirmation link (valid 48 h) | Proves the doctor owns the email address. Login is only possible after confirmation. |
| Forgot password | Reset link (valid 1 h) | Lets the owner of the address set a new password. The link can be used once. |

### How sending works

The app does not deliver email itself. `send_mail()` in `app.py` connects to an existing SMTP server
(Gmail, port 587), encrypts the connection with STARTTLS, logs in, and hands the message over.
The SMTP server then delivers it to the recipient.

Settings are read from environment variables at startup:
`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `MAIL_FROM`.

### Choose a mode

| | Demo mode | Real email mode |
|---|---|---|
| Setup | none | SMTP settings (see below) |
| Email account needed | no | yes (team account, or your own) |
| Confirmation / reset link | shown on screen (only on the computer running the app) and printed in the console | sent to the recipient's inbox |
| Intended for | trying the app, offline development, evaluation without an email account | the live demo, real use |

#### Demo mode (no setup)

Start the app without any email settings:

```powershell
python app.py
```

After registering or using "Forgot password", a blue box shows the link
("Demo mode (no SMTP configured). Email link: ..."). Click it to confirm the account or reset the password.
The link is only shown to a browser on the same computer as the app (`127.0.0.1`); browsers on other
computers never see it.
The full email text is also printed in the console.

The app also falls back to demo mode automatically if sending fails (wrong password, no network);
the console then shows `SMTP error: ...`.
Demo mode is for local use only (see Security notes).

#### Real email mode

**Team members** use the shared account `ehr.team.thd@gmail.com`. The app password is shared privately; ask the team.

**Anyone else** (e.g. running the code from the repository) uses their own email account: put your own
SMTP server, address and app password into `mail-settings.ps1` instead.

Steps:

1. Copy the example file:
   ```powershell
   Copy-Item mail-settings.example.ps1 mail-settings.ps1
   ```
2. In `mail-settings.ps1`, replace `PUT-APP-PASSWORD-HERE` with the app password (16 lowercase letters, no spaces).
   For Gmail, create it under Google Account > Security > App passwords (requires 2-Step Verification).
   The normal Gmail password does not work for SMTP.
3. Load the settings and start the app **in the same terminal**:
   ```powershell
   . .\mail-settings.ps1
   python app.py
   ```
4. Register a doctor: no blue box should appear, and the email arrives in the inbox.

Settings only last for that terminal window. After changing `mail-settings.ps1`, load it again and restart the app.

`mail-settings.ps1` is listed in `.gitignore`. Never commit the app password. If it is ever exposed,
delete it under Google Account > App passwords and create a new one.

For test accounts, Gmail plus addressing gives unlimited distinct addresses that all arrive in the same inbox,
e.g. `ehr.team.thd+doc1@gmail.com`, `ehr.team.thd+doc2@gmail.com`.

#### Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Blue demo box although settings were loaded | app started before loading, or in another terminal | load `mail-settings.ps1` and restart the app in the same terminal |
| `535 Username and Password not accepted` | normal Gmail password used, or wrong app password | use a 16-letter app password |
| App passwords page says "not available" | 2-Step Verification is off | turn on 2-Step Verification first |
| `timed out` | network blocks port 587 | try another network, e.g. a phone hotspot |

## Requirement checklist

| Requirement | Where |
|---|---|
| Navigation + static pages (EHR info, about us, login, registration) | `templates/index, ehr_info, about, login, register` |
| Registration, login, strong password suggestion, email confirmation, forgot password | `app.py` /register /confirm /login /forgot /reset |
| CRUD on patient EHR, each doctor sees only own patients | `app.py` /patients..., `own_patient_or_404()` |
| 3+ inputs, checkbox, radio, date + datepicker, textarea, image upload + display | `templates/patient_form.html`, `patient_view.html` |
| SUS survey with score calculation | /sus, /sus/results, `sus_score()` in `app.py` |

## Security notes

Details, including the vulnerabilities found, their fixes and how they were tested, are in
[`docs/SECURITY.md`](docs/SECURITY.md).

**Implemented**
- Passwords stored as hashes (Werkzeug); strong-password rules at registration and reset.
- CSRF token on every POST; logout and delete only via POST.
- Owner check on every patient record and image (`own_patient_or_404()`).
- Parameterised SQL everywhere.
- Uploads: file type whitelist, random file names, 5 MB limit. A rejected create or edit never deletes the existing image and leaves no orphan files.
- Session cookies are HttpOnly and SameSite=Lax.
- Confirmation and reset tokens expire and are single-use.
- Usernames are case-insensitive at registration and login (`dra` and `DrA` cannot be two different doctors).
- **No timing difference at login:** the password hash is checked for every attempt, also for unknown users,
  so the response time does not reveal whether an account exists.
- **No user enumeration on forgot password:** the page shows the same message
  ("If this address is registered, a reset link has been sent.") whether or not the email belongs to an account.
  Otherwise anyone could find out which doctors have an account by trying email addresses.
- SMTP credentials are kept in environment variables, never in the code or the repository.

**Known limitations**
- Demo-mode links are shown only to the local computer. Behind a reverse proxy every request looks local,
  so a deployed system must always configure SMTP.
- No rate limiting on login (unlimited password attempts).
- Registration reveals whether a username or email is already in use (common trade-off, see docs/SECURITY.md).
- The SUS results page is public.
- Sessions are not invalidated after a password reset.
- Deleting a patient removes the image file before the database row; if the database delete failed, the record would remain without its image.

For real use: HTTPS, rate limiting, audit logs, and real SMTP only. Use fictional patient data only.

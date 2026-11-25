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

### Setup (team)

The team sends from `ehr.team.thd@gmail.com` using a Google **app password**
(16 lowercase letters, generated under Google Account > Security > App passwords; requires 2-Step Verification).
The normal Gmail password does not work for SMTP.

1. Copy the example file and add the app password (ask the team, it is shared privately):
   ```powershell
   Copy-Item mail-settings.example.ps1 mail-settings.ps1
   ```
2. Load the settings and start the app **in the same terminal**:
   ```powershell
   . .\mail-settings.ps1
   python app.py
   ```

`mail-settings.ps1` is listed in `.gitignore`. Never commit the app password. If it is ever exposed,
delete it under Google Account > App passwords and create a new one.

For test accounts, Gmail plus addressing gives unlimited distinct addresses that all arrive in the team inbox,
e.g. `ehr.team.thd+doc1@gmail.com`, `ehr.team.thd+doc2@gmail.com`.

### Demo mode

Without SMTP settings, or if sending fails, the app falls back to demo mode: the email text is printed
in the console and the link is shown on screen, so the flow can be demonstrated offline.
Demo mode is intended for local development only (see Security notes).

## Requirement checklist

| Requirement | Where |
|---|---|
| Navigation + static pages (EHR info, about us, login, registration) | `templates/index, ehr_info, about, login, register` |
| Registration, login, strong password suggestion, email confirmation, forgot password | `app.py` /register /confirm /login /forgot /reset |
| CRUD on patient EHR, each doctor sees only own patients | `app.py` /patients..., `own_patient_or_404()` |
| 3+ inputs, checkbox, radio, date + datepicker, textarea, image upload + display | `templates/patient_form.html`, `patient_view.html` |
| SUS survey with score calculation | /sus, /sus/results, `sus_score()` in `app.py` |

## Security notes

**Implemented**
- Passwords stored as hashes (Werkzeug); strong-password rules at registration and reset.
- CSRF token on every POST; logout and delete only via POST.
- Owner check on every patient record and image (`own_patient_or_404()`).
- Parameterised SQL everywhere.
- Uploads: file type whitelist, random file names, 5 MB limit. A rejected create or edit never deletes the existing image and leaves no orphan files.
- Session cookies are HttpOnly and SameSite=Lax.
- Confirmation and reset tokens expire and are single-use.
- Usernames are case-insensitive at registration and login (`dra` and `DrA` cannot be two different doctors).
- **No user enumeration on forgot password:** the page shows the same message
  ("If this address is registered, a reset link has been sent.") whether or not the email belongs to an account.
  Otherwise anyone could find out which doctors have an account by trying email addresses.
- SMTP credentials are kept in environment variables, never in the code or the repository.

**Known limitations**
- Demo mode shows confirmation and reset links on screen. On a server without SMTP this would let anyone
  reset any doctor's password, so demo mode must never be used in production.
- No rate limiting on login (unlimited password attempts).
- Login of an unconfirmed account shows a different message than a wrong password.
- The SUS results page is public.
- Sessions are not invalidated after a password reset.
- Deleting a patient removes the image file before the database row; if the database delete failed, the record would remain without its image.

For real use: HTTPS, rate limiting, audit logs, and real SMTP only. Use fictional patient data only.

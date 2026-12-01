# EHR – Application of Health Informatics (THD, Prof. Dr. Mouzhi Ge)

Electronic Health Record web application from a doctor's point of view.
Python + Flask + SQLite · HTML5, CSS3, Bootstrap 5.3 · flatpickr (date picker).

## Two ways to run the app

The app sends emails for two features: the **confirmation link** after registering a doctor, and the
**reset link** for "Forgot password". It runs in one of two modes, chosen when it starts:

- **Demo mode:** no setup and no email account. Instead of sending an email, the app shows the link
  directly on the page (only in a browser on the same computer) and prints the email in the terminal.
  Use it to try the app, develop offline, or evaluate it without an email account.
- **Real email mode:** the app logs in to an email account (e.g. the team Gmail account) and really sends
  the email. The link arrives in the recipient's inbox only; the terminal shows just `Mail sent: <subject>`. Use it for the live demo and real use.

Both modes run the same code. The only difference is whether email settings are loaded before starting.

## 1. One-time setup

In PowerShell, in the project folder:

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python seed_demo.py
```

`seed_demo.py` is optional. It creates the demo doctor `dr.demo` (password `Demo-Pass-2026!`) with three
fictional patients, see [Demo data](#demo-data). Bootstrap, Bootstrap Icons and flatpickr are stored in
`static/vendor/`, so the app works offline.

In every new terminal, activate the virtual environment first: `venv\Scripts\activate`.

## 2. Start in demo mode

```powershell
python app.py
```

Open http://127.0.0.1:5000 once the terminal shows `Running on http://127.0.0.1:5000`. Stop with `Ctrl + C`.

**Register a doctor in demo mode**

1. Click **Register as doctor**. Enter full name, username, email (any address, it is not used) and a
   password with at least 10 characters, an uppercase and a lowercase letter, a digit and a special
   character (the page suggests one).
2. After submitting, a blue box shows "Demo mode (no SMTP configured). Email link: ...". Click the link.
3. The account is confirmed. Log in with the username and password.

"Forgot password" works the same way: the reset link appears in the blue box.

## 3. Start in real email mode

### 3.1 First time: create the settings file

All email settings go into one file, `mail-settings.ps1`, in the project folder (next to `app.py`).
It only exists on your computer and is ignored by Git, so the password never reaches GitHub.

Paste this whole block into the terminal, in the project folder. It creates the file:

```powershell
@'
$env:SMTP_HOST = "smtp.gmail.com"           # mail server of the provider
$env:SMTP_PORT = "587"                      # port of the mail server; 587 = encrypted with STARTTLS
$env:SMTP_USER = "ehr.team.thd@gmail.com"   # email address used to log in
$env:SMTP_PASS = "PUT-APP-PASSWORD-HERE"    # app password (16 letters, no spaces)
$env:MAIL_FROM = "ehr.team.thd@gmail.com"   # sender shown in the email
'@ | Set-Content -Path mail-settings.ps1 -Encoding UTF8
```

Then open it and enter your values. Keep the quotation marks, save (Ctrl+S) and close:

```powershell
notepad mail-settings.ps1
```

Which lines to change:

- **Team account:** only `SMTP_PASS`. Ask the team for the app password; it is shared privately,
  never in the repository.
- **Your own Gmail account:** `SMTP_USER` and `MAIL_FROM` (your address) and `SMTP_PASS` (your app password,
  see 3.2).
- **Another provider:** also `SMTP_HOST` and, if different, `SMTP_PORT` (see 3.3).

Write the password into the file, not into the terminal: PowerShell saves typed commands in a history file.

### 3.2 Own Gmail account: create an app password

The normal Gmail password does not work for sending from an app.

1. Turn on 2-Step Verification: Google Account > Security > 2-Step Verification.
2. Create an app password: Google Account > Security > App passwords
   (https://myaccount.google.com/apppasswords). Enter a name such as `EHR app`.
3. Google shows 16 letters. Copy them without spaces into `SMTP_PASS`.

### 3.3 Server name and port

The port belongs to the **mail server**, not to your computer. A mail server offers several services,
and the port number selects the one for sending email from an app.

- **Gmail:** server `smtp.gmail.com`, port `587`. Both are already in the file.
- **Other providers:** search the provider's help pages for "<provider> SMTP settings" and use the
  "SMTP server" (or "outgoing mail server") with **port 587** and **STARTTLS** (sometimes called TLS).
  The app only supports this combination. Port 465 (SSL from the start) and port 25 do not work with it.
- If `SMTP_PORT` is missing, the app uses 587.

Check that your network lets you reach the server:

```powershell
Test-NetConnection smtp.gmail.com -Port 587
```

`TcpTestSucceeded : True` means it is reachable. `False` means the network blocks the port: try another
network, e.g. a phone hotspot. Check this in the presentation room beforehand.

### 3.4 Check the login

Load the settings and test the login without starting the app:

```powershell
. .\mail-settings.ps1
python -c "import os, smtplib; s = smtplib.SMTP(os.environ['SMTP_HOST'], int(os.environ['SMTP_PORT']), timeout=10); s.starttls(); s.login(os.environ['SMTP_USER'], os.environ['SMTP_PASS']); print('LOGIN OK'); s.quit()"
```

`LOGIN OK` means the settings are correct. Otherwise see [Troubleshooting](#4-troubleshooting).

### 3.5 Start the app

```powershell
. .\mail-settings.ps1
python app.py
```

The dot and space at the start of the first line load the settings into this terminal. The app reads
them once when it starts, so both commands must run in the same terminal, and the app must be restarted
after changing the file.

**Register a doctor in real email mode**

1. Click **Register as doctor** and use an email address you can open. With Gmail, plus addressing gives
   as many test addresses as you need, all delivered to the same inbox:
   `ehr.team.thd+doc1@gmail.com`, `ehr.team.thd+doc2@gmail.com`.
2. No blue box appears. The page says "An email was sent to ...".
3. Open the email "Confirm your EHR account" and click the link. Log in.

**If the app behaves strangely or shows the wrong mode**

Sometimes an older copy of the app is still running in the background, for example in a terminal you
forgot about. Then the app may stay in the wrong mode even after you start it again. Close all copies
and start fresh in the mode you want.

Fresh start in **real email mode**:

```powershell
Get-Process python -ErrorAction SilentlyContinue | Stop-Process
. .\mail-settings.ps1
python app.py
```

Fresh start in **demo mode**:

```powershell
Get-Process python -ErrorAction SilentlyContinue | Stop-Process
Remove-Item Env:SMTP_HOST -ErrorAction SilentlyContinue
python app.py
```

The first line closes every running Python program, including any old copy of the app. In demo mode,
the second line removes email settings that may still be loaded in this terminal.

**Keep the password safe**

- Do not share `mail-settings.ps1` or upload it anywhere. Git ignores it automatically.
- Do not send anyone a screenshot or copy of the terminal that shows a line starting with `send: 'AUTH`.
  That line contains the password.
- If the password was shared by mistake, delete it in your Google Account under App passwords and
  create a new one. The old one then stops working.

## 4. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Browser shows "connection refused" | The app is not running | Start it again (section 2 or 3.5) |
| Back on the login page with "Your session has expired" | Automatic logoff after 30 minutes without activity or 12 hours after signing in | Sign in again (this is a security feature, see Security notes) |
| Signed out after restarting the app | Without `SECRET_KEY`, every start creates a new secret key | Sign in again, or set `$env:SECRET_KEY` to a long random text before `python app.py` |
| `running scripts is disabled on this system` when loading the settings | PowerShell blocks local scripts | Run once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `KeyError: 'SMTP_HOST'` in the login check | Settings not loaded in this terminal | Run `. .\mail-settings.ps1` first |
| Blue demo box although settings were loaded | App started before loading, or in another terminal, or an old app process is still running | Close old copies and start fresh (end of section 3.5) |
| `535 Username and Password not accepted` | Normal Gmail password used, or wrong app password | Use the 16-letter app password |
| App passwords page says "not available" | 2-Step Verification is off | Turn on 2-Step Verification first |
| `timed out` or `TcpTestSucceeded : False` | The network blocks port 587 | Try another network, e.g. a phone hotspot |
| Console shows `SMTP error: ...` and a blue box appears | Sending failed; the app fell back to demo mode | Run the login check (3.4) to see the reason |
| No email in the inbox | Spam folder, or a typo in the address | Check the spam folder and the address |
| "My patients" shows 0 records | Another doctor is signed in | Sign in as the doctor who created the patients |

**When a restart is needed**

| Change | Restart needed? |
|---|---|
| `app.py` changed | Yes (automatic only with `debug=True`) |
| New email settings in `mail-settings.ps1` | Yes; the app reads them only at start |
| `ehr.db` renamed or replaced | Yes; the running app keeps the old file open |
| Data added with `seed_demo.py` | No; the database is read on every page load |
| A template (`templates/*.html`) changed | Usually no; reload the page |

## Demo data

`seed_demo.py` creates a confirmed demo doctor with three fictional patients, so the application can be
tried without entering data first. All data is invented.

```powershell
python seed_demo.py
python app.py
```

Log in with **username** `dr.demo` and **password** `Demo-Pass-2026!`.

| Patient | Born | Content |
|---|---|---|
| Anna Schneider | 1984 | type 2 diabetes, metformin, penicillin allergy, lab result |
| Markus Huber | 1957 | hypertension, two medications, NSAID and latex allergies |
| Leila Hassan | 2001 | allergic rhinitis, pollen allergy |

Notes:

- The demo doctor is already confirmed and works in demo mode and in real email mode.
  Its email address `demo@example.com` does not exist, so "Forgot password" for this account only works
  in demo mode.
- The demo patients have no radiology image; add one via **Edit** to try the image functions.
- The script only adds data if `dr.demo` does not exist yet. To start again with fresh demo data,
  rename the database and run the script again (the app creates a new, empty `ehr.db` automatically):
  ```powershell
  Rename-Item ehr.db ehr-old.db
  python seed_demo.py
  ```
- Each doctor sees only their own patients. Register a second doctor to see that the demo patients
  are not visible to other accounts.

### Demo data troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| "My patients" shows 0 records | Another doctor is signed in; each doctor sees only their own patients | Sign out and sign in as `dr.demo` |
| Sign-in as `dr.demo` fails | The password was changed, e.g. while testing "Forgot password" | Start with fresh demo data (see above) |
| `seed_demo.py` prints the login but nothing changes | `dr.demo` already exists, so the script adds nothing | Check the data, or start with fresh demo data |

Check what the database contains (PowerShell):

```powershell
python -c "import sqlite3; c=sqlite3.connect('ehr.db'); d=c.execute('SELECT id FROM doctors WHERE username=?', ('dr.demo',)).fetchone(); print('dr.demo exists:', d is not None); print('patients of dr.demo:', c.execute('SELECT COUNT(*) FROM patients WHERE doctor_id=?', d).fetchone()[0] if d else '-')"
```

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
| `tests/test_validation.py` | Plausibility and length limits of patient data; browser limits of the vital signs |
| `tests/test_register_email.py` | Email check on the registration form |
| `tests/test_inline_errors.py` | Every field error appears under its field, not in a banner at the top |
| `tests/test_ehr.py` | Original end-to-end flow (a script, also run by pytest: `python tests/test_ehr.py`) |
| `tests/test_pages.py` | HTML structure of every page: nesting, duplicate ids, labels, escaped names |
| `tests/test_password_suggestion.py` | The suggested password: random, 14 characters, all character types |

Full description of every test, the manual tests and the bugs they found: [`docs/TESTING.md`](docs/TESTING.md).
What was changed and what is still open: [`docs/FIXES.md`](docs/FIXES.md).

The tests always run in demo mode and never send real email, even if the mail settings are loaded
in the terminal.

## How email works

| Feature | Email sent | Purpose |
|---|---|---|
| Registration | Confirmation link (valid 48 h) | Proves the doctor owns the email address. Login is only possible after confirmation. |
| Forgot password | Reset link (valid 1 h) | Lets the owner of the address set a new password. The link can be used once. |

The app does not deliver email itself. `send_mail()` in `app.py` connects to the SMTP server
(port 587), encrypts the connection with STARTTLS, logs in, and hands the message over. The mail
server then delivers it to the recipient.

The settings travel like this: `mail-settings.ps1` sets environment variables in the terminal;
`python app.py` reads them once at startup with `os.environ.get(...)` into `app.config`;
`send_mail()` uses them. If `SMTP_HOST` is empty, `send_mail()` sends nothing and the app shows the
demo link instead. Keeping the settings in environment variables keeps the password out of the code
and lets everyone use their own account with the same code.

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
- Patient data is validated on the server: type, range, length and plausibility of every field
  (e.g. systolic blood pressure must be higher than diastolic). Rules: [`docs/TESTING.md`](docs/TESTING.md), section 5.3.
- Uploads: file type whitelist, random file names, 5 MB limit. A rejected create or edit never deletes the existing image and leaves no orphan files.
- Images are checked by their content, not only by the file ending: the first bytes must be those of a PNG, JPG, GIF or
  WEBP image, and the file is stored with the ending of its real content (section 9 of `docs/SECURITY.md`).
- Deleting a patient removes the database row first and the image afterwards, so a failed delete never leaves
  a record without its image.
- Session cookies are HttpOnly and SameSite=Lax.
- Automatic logoff: a doctor is signed out after 30 minutes without activity and 12 hours after signing in
  (details: [`docs/SECURITY.md`](docs/SECURITY.md), section 5).
- The session cookie is signed with a secret key: `SECRET_KEY` from the environment, otherwise a new random key
  at every start. On a real server, set `SECRET_KEY` so sessions survive restarts (section 6 of `docs/SECURITY.md`).
- In real email mode, confirmation and reset links are never printed to the terminal, only sent to the inbox
  (section 7 of `docs/SECURITY.md`). Demo mode prints the full email, because the terminal is the only place to see it.
- Confirmation and reset tokens expire and are single-use.
- Usernames are case-insensitive at registration and login (`dra` and `DrA` cannot be two different doctors).
- **No timing difference at login and registration:** the password hash is checked for every login attempt, also
  for unknown users, and computed for every valid registration, also for an email that is already registered. The
  response time does not reveal whether an account exists.
- **Safe redirect after login:** the app returns only to pages of this site (`?next=`); links to other sites,
  backslashes and invisible characters such as tab lead to the patient list (section 8 of `docs/SECURITY.md`).
- **Suggested password:** random, 14 characters with lower case, upper case, digit and symbol.
- **Dependencies:** `requirements.txt` limits Flask and Flask-Limiter to the tested major versions.
- **No user enumeration on forgot password:** the page shows the same message
  ("If this address is registered, a reset link has been sent.") whether or not the email belongs to an account.
  Otherwise anyone could find out which doctors have an account by trying email addresses.
- **Rate limiting on login and forgot password:** at most 5 sign-in or reset requests (POST) per minute for each
  combination of IP address and username or email (Flask-Limiter). Opening the pages is not limited. Above the limit the
  page shows "Too many attempts. Please try again later."
- **Sessions end after a password reset:** a reset increases the doctor's `session_version`, so every older session is signed out.
- **Registration with an email that is already in use** shows the same message as a new registration
  ("An email was sent to ...") and the owner of the address gets a notice by email.
- SMTP credentials are kept in environment variables, never in the code or the repository.

**Known limitations**
- Demo-mode links are shown only to the local computer. Behind a reverse proxy every request looks local,
  so a deployed system must always configure SMTP.
- Rate limiting is kept in memory (`memory://`): the counters reset when the server restarts and are not shared between
  several server processes. A production system would use a shared store such as Redis.
- Registration reveals whether a username is already in use (common trade-off, see docs/SECURITY.md). An email that is already in use is not revealed.
- The SUS results page is public.
- If deleting an image file fails after its patient was deleted, the file stays as an orphan. It is never shown;
  the orphan check in docs/TESTING.md (6.6) lists such files. A production system would clean them up automatically.
- Patients are deleted permanently. A production EHR would keep records (soft delete) because of legal retention
  periods (in Germany at least 10 years, § 630f BGB).

For real use: HTTPS, a shared rate-limit store, audit logs, and real SMTP only. Use fictional patient data only.

<<<<<<< HEAD
# EHR Application of Health Informatics (THD, Prof. Dr. Mouzhi Ge)

Hand-made EHR web application from a doctor's point of view.
Python + Flask + SQLite · HTML5, CSS3, Bootstrap 5.3 · flatpickr (date picker). No other JS libraries.

## Run
```bash
python -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install -r requirements.txt
python seed_demo.py        # optional: demo doctor dr.demo / Demo-Pass-2026! + 3 fictional patients
python app.py              # open http://127.0.0.1:5000
```
Bootstrap, Bootstrap Icons and flatpickr are stored in `static/vendor/`, so the app works offline.

## Email (registration confirmation, forgot password)
Set SMTP variables to send real emails:
`SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, MAIL_FROM` (and `SECRET_KEY`).
Without SMTP the app runs in **demo mode**: the email text is printed in the console and the link is shown on screen,
so the full flow can be demonstrated offline.

## Requirement checklist
| Requirement | Where |
|---|---|
| Navigation + static pages (EHR info, about us, login, registration) | `templates/index, ehr_info, about, login, register` |
| Registration, login, strong password suggestion, email confirmation, forgot password | `app.py` /register /confirm /login /forgot /reset |
| CRUD on patient EHR, each doctor sees only own patients | `app.py` /patients..., `own_patient_or_404()` |
| 3+ inputs, checkbox, radio, date + datepicker, textarea, image upload + display | `templates/patient_form.html`, `patient_view.html` |
| SUS survey with score calculation | /sus, /sus/results, `sus_score()` in `app.py` |
| Tests | `python tests/test_ehr.py` |

## Security notes
Password hashes (Werkzeug), CSRF token on every POST, owner check on every record and image access,
upload whitelist + random file names + 5 MB limit, parameterised SQL, HttpOnly/SameSite cookies, token expiry.
For real use add HTTPS, rate limiting and audit logs. Use fictional data only.
=======
# EHR-project
EHR 
>>>>>>> 8ff5aca95fbe32fc5a0500570c2f8275a9335a6e

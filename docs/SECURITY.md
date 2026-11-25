# Security documentation

This document describes the security measures of the EHR application, the vulnerabilities found
during testing, how they were fixed, and how the fixes were verified.
A short summary is in the Security notes section of the README.

## Overview

| Area | Measure | Status |
|---|---|---|
| Passwords | Stored as hashes (Werkzeug); strong-password rules at registration and reset | Implemented |
| Requests | CSRF token on every POST; logout and delete only via POST | Implemented |
| Access control | Every patient record and image is checked against the logged-in doctor (`own_patient_or_404()`) | Implemented |
| Database | Parameterised SQL everywhere | Implemented |
| Uploads | File type whitelist, random file names, 5 MB limit | Implemented |
| Account links | Confirmation (48 h) and reset (1 h) tokens expire and are single-use | Implemented |
| Usernames | Case-insensitive at registration and login | Implemented |
| Forgot password | Same response for every email address (no user enumeration) | Fixed, see section 1 |
| Credentials | SMTP app password only in environment variables, never in the repository | Implemented |
| Demo mode | Links shown on screen when no SMTP is configured | Known limitation, see section 1.6 |
| Login | No rate limiting; unconfirmed accounts get a different message | Open |

---

## 1. User enumeration on "Forgot password"

### 1.1 Threat

**User enumeration** is a weakness where an application reveals whether a given username or email address
has an account. An attacker can test a list of addresses and obtain the list of registered users.

In an EHR this list is sensitive in itself: it reveals which doctors use the system and therefore where
they work. It is also the first step of further attacks:

- **Targeted password guessing** against accounts that are known to exist.
- **Phishing**: convincing emails ("Your EHR account has been locked, click here") sent only to real users.

The forgot-password page is a typical place for this weakness, because it is reachable without logging in
and takes an email address as input.

### 1.2 Where it occurred

Route `/forgot`, function `forgot()` in `app.py`. With an SMTP server configured, the page answered
differently depending on whether the address was registered:

| Email entered | Message shown |
|---|---|
| registered | "An email was sent to dra@example.com." |
| not registered | "If this address is registered, a reset link has been sent." |

The difference is enough to tell registered from unregistered addresses.

### 1.3 Cause

```python
if d:                                   # email belongs to a doctor
    t = make_token(d["id"], "reset", 1)
    link = url_for("reset", token=t, _external=True)
    mail_and_flash(email, "Reset your EHR password", body, link)
else:                                   # unknown email
    flash("If this address is registered, a reset link has been sent.", "info")
return redirect(url_for("login"))
```

The `if/else` gives each case its own message. The `else` branch already used a neutral message,
but the `if` branch called `mail_and_flash()`, which always shows
"An email was sent to <address>" after a successful send and so confirms the account.

### 1.4 Fix

```python
if d:                                   # email belongs to a doctor
    t = make_token(d["id"], "reset", 1)
    link = url_for("reset", token=t, _external=True)
    body = f"Hello Dr. {d['full_name']}, ... {link} ..."
    if not send_mail(email, "Reset your EHR password", body):
        flash(f'Demo mode (no SMTP configured). Email link: <a href="{link}">{link}</a>', "info")
flash("If this address is registered, a reset link has been sent.", "info")   # every request
return redirect(url_for("login"))
```

Changes:

1. The reset email is sent with `send_mail()` directly. Unlike `mail_and_flash()`, it shows no message.
2. The `else` branch is removed. The neutral message is placed after the `if` block, so it is shown
   for every request, registered or not.
3. The response is the same in both cases: the same message and the same redirect to the login page.

Only the owner of the address learns whether an account exists, by receiving the email.

### 1.5 Verification

**Automated test** (`tests/test_auth.py`):

```python
def test_forgot_same_message_for_known_and_unknown_email(app, monkeypatch):
    monkeypatch.setattr(ehr, "send_mail", lambda to, subject, body: True)   # simulate a working SMTP server
    make_doctor(app, "dra")                                                  # registered email: dra@test.de
    c = anon_client(app)
    known = c.post("/forgot", data={"_csrf": CSRF, "email": "dra@test.de"}, follow_redirects=True).data
    unknown = c.post("/forgot", data={"_csrf": CSRF, "email": "nobody@test.de"}, follow_redirects=True).data
    assert b"If this address is registered" in known
    assert b"If this address is registered" in unknown
    assert b"dra@test.de" not in known
```

- `monkeypatch` replaces `send_mail()` during the test so that it reports success without sending email.
  This makes the test independent of a network and an email account.
- The test was written before the fix and **failed** (the registered address received
  "An email was sent to dra@test.de"). After the fix it **passes**. The full test suite passes.

**Manual test with a real SMTP server** (Gmail, port 587, STARTTLS, app password):

| Test case | Input | Expected result | Result |
|---|---|---|---|
| Reset request, registered address | `ehr.team.thd+doc4@gmail.com` | neutral message; reset email received; new password works | Pass |
| Reset request, unknown address | `nobody@example.com` | identical neutral message; no email sent | Pass |
| Sent log | team account, Sent folder | only the expected emails | Pass |

### 1.6 Remaining risk: demo mode

When no SMTP server is configured, or sending fails, the app shows the reset link on screen so that
the flow can be demonstrated offline. In this mode:

- the blue box appears only for registered addresses, so the account's existence is still visible, and
- whoever requests the reset sees the link and could set a new password for that doctor.

Demo mode is therefore acceptable only on a developer's own computer. A deployed system must always
have SMTP configured. Restricting demo mode to local requests is a possible improvement.

### 1.7 Related open issues

The same idea (do not reveal whether an account exists) applies elsewhere:

- **Login of an unconfirmed account** shows "Please confirm your email address first" instead of the
  wrong-password message, which reveals that the account exists.
- **No rate limiting** on login and forgot password, so an attacker can try many addresses or passwords quickly.

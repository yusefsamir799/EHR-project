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
| Demo mode | Links shown on screen only to a browser on the same computer | Fixed, see section 2 |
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

This has been restricted to local requests, see section 2.

### 1.7 Related open issues

The same idea (do not reveal whether an account exists) applies elsewhere:

- **Login of an unconfirmed account** shows "Please confirm your email address first" instead of the
  wrong-password message, which reveals that the account exists.
- **No rate limiting** on login and forgot password, so an attacker can try many addresses or passwords quickly.

---

## 2. Demo-mode links visible to any browser

### 2.1 Threat

Without SMTP configuration, or when sending fails, the app runs in demo mode and shows the confirmation
or reset link on screen instead of emailing it. If the app ran on a server without SMTP, anyone could:

- open "Forgot password", enter a doctor's email address, receive the reset link on their own screen,
  set a new password and take over the account, and
- register with someone else's email address and confirm it without access to that mailbox.

### 2.2 Where it occurred

`mail_and_flash()` (used by registration) and the demo branch in `forgot()` in `app.py`.
Both showed the link to whichever browser sent the request.

### 2.3 Fix

Demo links are only shown to a browser running on the same computer as the app.
Flask provides the address of the requesting computer as `request.remote_addr`;
`127.0.0.1` (IPv4) and `::1` (IPv6) always mean "this computer".

```python
def is_local_request():
    """True only when the browser runs on the same computer as the app."""
    return request.remote_addr in ("127.0.0.1", "::1")

def show_demo_link(link):
    """Demo mode: show the email link on screen, but only to a browser on this computer."""
    if is_local_request():
        flash(f'Demo mode (no SMTP configured). Email link: <a href="{link}">{link}</a>', "info")

def mail_and_flash(to, subject, body, link):
    if send_mail(to, subject, body):
        flash(f"An email was sent to {to}.", "success")
    elif is_local_request():
        show_demo_link(link)
    else:
        flash("The email could not be sent. Please contact the administrator.", "warning")
```

In `forgot()`, the demo branch calls `show_demo_link(link)`. A remote browser therefore sees only the
neutral message, which also removes the remaining user-enumeration signal of section 1.6.

| Request from | SMTP works | No SMTP (demo mode) |
|---|---|---|
| same computer (`127.0.0.1`) | email sent | link shown on screen |
| another computer | email sent | no link; registration shows "could not be sent", forgot password shows the neutral message |

The offline demo on the developer's own computer keeps working unchanged.

### 2.4 Verification

Automated tests in `tests/test_auth.py`. A request from another computer is simulated with
`environ_base={"REMOTE_ADDR": "203.0.113.5"}`; the automated tests run without SMTP, i.e. in demo mode.

| Test | Expected | Before fix | After fix |
|---|---|---|---|
| `test_forgot_demo_link_hidden_for_remote_request` | no `/reset/` link for a remote browser | Fail | Pass |
| `test_register_demo_link_hidden_for_remote_request` | no `/confirm/` link for a remote browser | Fail | Pass |
| `test_forgot_demo_link_shown_for_local_request` | link still shown on the same computer | Pass | Pass |

The full test suite passes after the change.

### 2.5 Remaining risk

If the app were deployed behind a reverse proxy on the same machine (e.g. nginx forwarding to Flask),
every request would appear to come from `127.0.0.1` and the restriction would not apply.
A deployed system must always configure SMTP; for production, demo mode should be switched off completely.

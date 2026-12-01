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
| Uploads | File type whitelist, content check (magic number), file stored with the ending of its real content, random file names, 5 MB limit | Content check fixed, see section 9 |
| Account links | Confirmation (48 h) and reset (1 h) tokens expire and are single-use | Implemented |
| Usernames | Case-insensitive at registration and login | Implemented |
| Forgot password | Same response for every email address (no user enumeration) | Fixed, see section 1 |
| Credentials | SMTP app password only in environment variables, never in the repository | Implemented |
| Demo mode | Links shown on screen only to a browser on the same computer | Fixed, see section 2 |
| Login messages | Unknown user, wrong password and unconfirmed account with wrong password get the same message | Checked, see section 3 |
| Registration | An existing email gets the same answer and the same response time as a new one; a taken username is still reported | Email fixed (message: section 3, time: section 4.8), username a known limitation, see section 3.4 |
| Login timing | Password hash is checked for every login attempt, also for unknown users | Fixed, see section 4 |
| Login and forgot password | Rate limiting: 5 attempts (POST) per minute per IP address and username or email | Implemented, see section 3.4 |
| Password reset | Older sessions are signed out after a reset (`session_version`) | Implemented |
| Session time limits | Signed out after 30 minutes without activity and 12 hours after signing in | Implemented, see section 5 |
| Secret key | The key that signs the session cookie comes from the environment or is generated randomly at every start; the public default key is no longer used | Fixed, see section 6 |
| Server console | In real email mode the console shows only the subject of a sent email, never the body or the link; demo mode still prints the full email | Fixed, see section 7 |
| Redirect after login | `?next=` is followed only to pages on this site; other sites, backslashes and control characters lead to the patient list | Fixed, see section 8 |
| Suggested password | Random, 14 characters, all character types (about 2^86 possibilities instead of 90,720) | Fixed, see section 10 |
| Dependencies | Flask and Flask-Limiter limited to the tested major versions in `requirements.txt` | Fixed, see section 11 |

---

## Background: account enumeration and healthcare security

This section explains the common idea behind sections 1 to 4: what account enumeration is,
how it is prevented, and why it matters for an electronic health record (EHR).

### What account enumeration is

Account enumeration is a weakness where an application reveals whether a username or email address
has an account. Any observable difference between "account exists" and "account does not exist" is enough:

| Channel | Example |
|---|---|
| Message text | "An email was sent to ..." vs. "If this address is registered ..." |
| Status code or redirect | 302 for one case, 200 for the other |
| Page content or links | a demo link that appears only for registered addresses |
| Response time | a slow password check that only runs for existing users |

By testing a list of addresses, an attacker obtains the list of real accounts. Enumeration does not give
access by itself; it is the first step that makes later attacks targeted and efficient.

### Why it matters in an EHR

The accounts in this system belong to doctors, and behind every doctor account are patient records.
A typical attack chain:

1. **Enumeration:** find out which doctors have an account (and, indirectly, where they work).
2. **Targeted attack:** guess passwords only for real accounts, reuse passwords leaked from other websites
   (credential stuffing), or send convincing phishing emails ("Your EHR account has been locked").
3. **Account takeover:** one successful login gives access to all patient records of that doctor.

Patient records contain health data, which has the highest level of protection in data protection law.
A breach affects patients who never interacted with the attacker. Preventing step 1 makes steps 2 and 3
harder, slower and easier to detect.

### The solution: indistinguishable responses, in layers

The principle is that **every failed attempt must look the same from outside**, through every channel.
No single measure is enough; the measures form layers (defence in depth):

| Layer | Measure | Where in this project | Status |
|---|---|---|---|
| Content | Same neutral message for registered and unknown addresses | Forgot password (section 1), login (section 3) | Done |
| Content | No demo links for remote browsers | Demo mode (section 2) | Done |
| Time | Password hash checked for every login attempt | Login (section 4) | Done |
| Time | Send emails in the background | Forgot password with SMTP (section 4.7) | Open |
| Volume | Rate limiting of login and reset attempts | Login, forgot password | Done (5 per minute, POST only) |
| Accepted trade-off | Registration states that a username or email is taken | Registration (section 3.4) | Documented |

The last row shows that enumeration resistance is weighed against usability. Registration usually reveals
existing accounts because the alternative confuses legitimate users; this is a documented decision,
not an oversight.

### Relation to healthcare security standards and regulation

| Framework | Relevant requirement | How this project relates |
|---|---|---|
| EU GDPR, Article 9 | Health data is a special category of personal data; processing is prohibited unless an exception applies, for example health care provided by professionals bound by secrecy. | The application processes patient health data, so the highest protection level applies, even though only fictional data is used here. |
| EU GDPR, Article 32 | Appropriate technical and organisational measures for a level of security appropriate to the risk, including a process for regularly testing, assessing and evaluating their effectiveness. | Each security measure has automated tests that run with the test suite; this document records the assessment. |
| EU GDPR, Article 25 | Data protection by design and by default. | Security issues are handled during development, with tests written before the fixes. |
| ISO 27799:2025 | Information security controls for health organizations, based on ISO/IEC 27002:2022; its scope explicitly includes electronic health record systems. | Access control, authentication and secure development practices in this project follow the same control areas. |
| NIST SP 800-63B-4 | Verifiers shall implement rate limiting of failed authentication attempts (at most 100 consecutive failures per account). | Partly implemented: 5 attempts per minute per IP address and username or email. There is no limit of consecutive failures per account, and the counters are kept in memory. |
| OWASP Web Security Testing Guide and Authentication Cheat Sheet | Consistent responses for failed authentication, including response time; protection against automated attacks. | Sections 1, 3 and 4. |

### Limits of this assessment

This is a university project with fictional data. It is not certified against any of the standards above
and has not had an external security review. A production EHR would additionally need HTTPS, a shared rate-limit store,
multi-factor authentication for clinicians, audit logging of record access, backups, and an organisational
information security management system (for example according to ISO/IEC 27001 with ISO 27799).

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
if d:  # email belongs to a doctor
    t = make_token(d["id"], "reset", 1)
    link = url_for("reset", token=t, _external=True)
    mail_and_flash(email, "Reset your EHR password", body, link)
else:  # unknown email
    flash("If this address is registered, a reset link has been sent.", "info")
return redirect(url_for("login"))
```

The `if/else` gives each case its own message. The `else` branch already used a neutral message,
but the `if` branch called `mail_and_flash()`, which always shows
"An email was sent to <address>" after a successful send and so confirms the account.

### 1.4 Fix

```python
if d:  # email belongs to a doctor
    t = make_token(d["id"], "reset", 1)
    link = url_for("reset", token=t, _external=True)
    body = f"Hello Dr. {d['full_name']}, ... {link} ..."
    if not send_mail(email, "Reset your EHR password", body):
        flash(
            f'Demo mode (no SMTP configured). Email link: <a href="{link}">{link}</a>',
            "info",
        )
flash(
    "If this address is registered, a reset link has been sent.", "info"
)  # every request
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
    monkeypatch.setattr(
        ehr, "send_mail", lambda to, subject, body: True
    )  # simulate a working SMTP server
    make_doctor(app, "dra")  # registered email: dra@test.de
    c = anon_client(app)
    known = c.post(
        "/forgot", data={"_csrf": CSRF, "email": "dra@test.de"}, follow_redirects=True
    ).data
    unknown = c.post(
        "/forgot",
        data={"_csrf": CSRF, "email": "nobody@test.de"},
        follow_redirects=True,
    ).data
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

- **Login of an unconfirmed account**: checked in section 3; not a vulnerability.
- **Registration** reveals whether a **username** is taken (a known limitation); an existing **email** is no longer revealed. See section 3.4.
- **Rate limiting** on login and forgot password: 5 attempts (POST) per minute per IP address and username or email. The counters are in memory and reset when the server restarts.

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
        flash(
            f'Demo mode (no SMTP configured). Email link: <a href="{link}">{link}</a>',
            "info",
        )


def mail_and_flash(to, subject, body, link):
    if send_mail(to, subject, body):
        flash(f"An email was sent to {to}.", "success")
    elif is_local_request():
        show_demo_link(link)
    else:
        flash(
            "The email could not be sent. Please contact the administrator.", "warning"
        )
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

---

## 3. Login messages and account enumeration

### 3.1 Suspicion

The login page shows "Please confirm your email address first" for unconfirmed accounts.
The suspicion was that this message reveals that an account exists, like the forgot-password issue in section 1.

### 3.2 Analysis

```python
if not d or not check_password_hash(d["password_hash"], pw):
    flash("Wrong username or password.", "danger")
elif not d["confirmed"]:
    flash("Please confirm your email address first (check your inbox).", "warning")
```

The `elif` branch is only reached when the account exists **and** the password is correct.

| Attempt | Message |
|---|---|
| unknown username | "Wrong username or password." |
| existing unconfirmed account, wrong password | "Wrong username or password." |
| existing unconfirmed account, correct password | "Please confirm your email address first" |

The confirmation hint is only shown to someone who already knows the password, normally the owner.
Someone guessing usernames or emails always receives the same message. **Result: not a vulnerability; no code change.**

### 3.3 Verification

`test_unconfirmed_account_wrong_password_gets_generic_message` in `tests/test_auth.py` creates an
unconfirmed doctor and logs in with a wrong password. It asserts that the generic message is shown and the
confirmation hint is not. The test passes on the existing code and protects this behaviour against future
changes (for example, swapping the order of the two checks).

### 3.4 Remaining enumeration paths (known limitations)

- **Registration:** registering with a username that is already in use shows
  "Username is already registered." This reveals that the username exists. Most web applications
  accept this trade-off. For an email that is already in use, the application now answers like a new
  registration ("An email was sent to ...") and sends the owner a notice by email, so the email address is not revealed.
- **Response time at login:** fixed, see section 4.
- **Response time at forgot password:** emails are now sent in a background thread (PR #17), so the response
  no longer waits for the mail server. Not covered by an automated test.
- **Response time at registration:** fixed, see section 4.8. Before the fix, a new email took about 60 ms
  longer than an existing one, because only a new registration computed the password hash.
- **Rate limiting:** both paths are limited to 5 attempts (POST) per minute per IP address and username or email. The limit is not shared between server processes.

---

## 4. Login response time reveals existing accounts (timing attack)

### 4.1 Security gap

**Summary.** The login page returned the same message for unknown users and wrong passwords,
but not in the same time. The response time revealed whether a username exists.

**Background.** Passwords are stored as hashes. Hash functions for passwords (Werkzeug uses scrypt) are
deliberately slow, so that stolen hashes cannot be cracked quickly. Checking one password takes tens of
milliseconds.

**Cause.** In `login()` the hash check was part of an `or` expression:

```python
if not d or not check_password_hash(d["password_hash"], pw):
    flash("Wrong username or password.", "danger")
```

Python evaluates `or` from left to right and stops at the first true value (short-circuit evaluation).
For an unknown username, `d` is `None`, so `not d` is true and `check_password_hash` is never called.
For an existing username, the slow check runs.

**Impact.** An attacker sends login attempts for a list of usernames or email addresses and measures the
response time. Fast answers mean "no account", slow answers mean "account exists". This produces the same
result as the message-based enumeration in section 1: a list of real doctor accounts, usable for targeted
password guessing and phishing. The attack needs no special access and can be fully automated.

**Measurement before the fix** (median of five attempts with a wrong password, Flask test client):

| Username | Response time |
|---|---|
| existing (`dra`) | 63.7 ms |
| unknown (`nobody`) | 0.9 ms |

The difference is about 70-fold and clearly measurable.

### 4.2 Industry practice

| Principle | Source | Meaning |
|---|---|---|
| Response time is an enumeration signal | OWASP Web Security Testing Guide, *Testing for Account Enumeration* | Testers compare not only the content of responses but also how long they take. |
| Run the password hasher for unknown users | Django authentication backend (ticket #20760) | If the user does not exist, Django still runs the default password hasher once "to reduce the timing difference between an existing and a nonexistent user". |
| Same cost for the dummy check | Django `hashers.py` | The extra hash must use the same algorithm and work factor as real hashes; otherwise the times still differ. |
| Same response in every failure case | OWASP Authentication Cheat Sheet | Identical message, status code and redirect for unknown user and wrong password. |
| Rate limiting | OWASP Authentication Cheat Sheet | Limits the number of attempts, so collecting many timing samples becomes impractical. |
| No timing measurements in automated tests | Django developers, ticket #20760 | Test machines are not controlled environments; timing tests give unreliable results. |

The mitigation reduces the difference to the noise level; it does not guarantee identical times. This is
accepted practice, because the remaining differences are small compared to network jitter.

### 4.3 Applied fix

```python
# Hash of a random password, made with the same method and cost as real password hashes.
# Used by login() for unknown users so every login attempt takes about the same time.
DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(16))

# in login():
password_ok = check_password_hash(d["password_hash"] if d else DUMMY_HASH, pw)
if not d or not password_ok:
    flash("Wrong username or password.", "danger")
```

| Industry principle | How it is applied |
|---|---|
| Run the hasher for unknown users | `check_password_hash` is called before the `if`, for every attempt. Unknown users are checked against `DUMMY_HASH`. |
| Same cost as real hashes | `DUMMY_HASH` is created with `generate_password_hash`, the same function and default settings (`scrypt:32768:8:1`) used at registration. |
| No new way to log in | The dummy password is random and never stored or shown; `if not d` still rejects unknown users. |
| Same response in every failure case | Message, status code (200) and page are unchanged (see sections 1 and 3). |
| Rate limiting | Implemented for login and forgot password (5 per minute, POST). |

### 4.4 Testing approach

There are two ways to test a timing fix. Only one is suitable for an automated test suite.

| Approach | Idea | Reliable? | Reason |
|---|---|---|---|
| **Measure response times** and assert they are similar | Directly checks the symptom | **No** | Times depend on the machine, its current load, power saving and other programs. The same test can pass on one run and fail on the next ("flaky test"). Thresholds that never fail are too loose to detect the bug. |
| **Check the cause**: count how often the password hash is checked | If the slow check runs for every attempt, the time is equal by construction | **Yes** | The number of calls is deterministic: it is the same on every machine and every run. It fails exactly when the cause of the gap returns. |

The automated tests therefore use the second approach. Time measurement is used once, manually,
to show that the gap existed and that the fix closes it (4.1 and 4.6).

**How calls are counted.** pytest's `monkeypatch` temporarily replaces `check_password_hash` inside `app.py`
with a wrapper that records each call and then runs the real function:

```python
def count_hash_checks(monkeypatch):
    """Replace check_password_hash with a wrapper that records every call."""
    calls = []
    real = ehr.check_password_hash
    monkeypatch.setattr(
        ehr, "check_password_hash", lambda h, p: calls.append(h) or real(h, p)
    )
    return calls
```

The login behaves exactly as before, because the real function still decides the result.
After the test, pytest restores the original function automatically.

### 4.5 Tests

| Test | Idea | Why it is needed | Before fix | After fix |
|---|---|---|---|---|
| `test_login_unknown_user_still_checks_a_password_hash` | Log in as `nobody`; expect exactly one hash check | Detects the gap itself: without the fix the check is skipped | Fail (0 calls) | Pass |
| `test_login_existing_user_checks_password_hash_once` | Log in as an existing user with a wrong password; expect exactly one hash check | Protects against an over-correction: checking twice would make existing users slower and create a new gap | Pass | Pass |
| `test_dummy_hash_uses_same_method_as_real_hashes` | Compare the method prefix of `DUMMY_HASH` (e.g. `scrypt:32768:8:1`) with a freshly generated hash | A dummy with a cheaper method would still be faster; this checks the "same cost" principle | Fail (no `DUMMY_HASH`) | Pass |

All three tests were written before the fix; two failed as expected (red), and all pass after the fix (green).
The full test suite passes.

### 4.6 Result

| Username | Before | After |
|---|---|---|
| existing (`dra`) | 63.7 ms | 57.6 ms |
| unknown (`nobody`) | 0.9 ms | 58.0 ms |

The difference fell from about 63 ms to below 1 ms, which is within normal measurement noise.

### 4.7 Remaining risks

- **Forgot password with real SMTP:** emails are sent in a background thread (PR #17), so the response no
  longer waits for the mail server. A production system would use a job queue, which also retries failed
  deliveries. Not covered by an automated test.
- **Rate limiting:** login and forgot password allow 5 attempts per minute per IP address and username or email. This adds a second layer on top of the small timing signal.
- **Future change of the hashing method:** if a later Werkzeug version uses a different default, old stored
  hashes could take a different time than the new dummy hash. Re-hashing passwords at the next successful
  login would close this gap.

### 4.8 Same gap at registration (PR #33)

**Gap.** Registration had the same timing side channel as login. Both paths showed the same message
(section 3), but only a new email computed the password hash:

| Email | Work done | Response |
|---|---|---|
| New | Password hash (about 60 ms), account, token, email | slow |
| Already registered | Notice to the owner, no hash | fast |

An attacker could register with a doctor's address and measure: a fast answer meant "already registered".

**Fix.** `register()` computes the hash right after the form is valid, **before** it decides which path to
take. Both paths now do the same slow work; for a new email the hash is stored, for an existing email it is
discarded. The new account uses the same hash value, so the password is hashed exactly once.

**Testing approach.** Measuring milliseconds in a test is unreliable (the result depends on the load of the
computer). As in 4.4, a spy replaces `generate_password_hash` and counts its calls, which tests the cause of
the delay instead of the delay itself.

| Test | Idea | Before fix | After fix |
|---|---|---|---|
| `test_register_existing_email_still_computes_a_password_hash` | An existing email also computes one hash | Fail (0 calls) | Pass |
| `test_register_new_email_computes_password_hash_once` | A new email computes exactly one hash, not two | Pass | Pass (guard against over-correction) |

**Remaining risk.** The new-email path still writes the account and a token to the database (a few
milliseconds). This is far below normal network jitter and not practically measurable.

## 5. Session time limits (automatic logoff)

### 5.1 Security gap

Before this change, a session had no time limit set by the application. The session cookie stayed valid until
the browser was closed, and Flask accepts a signed session cookie for up to 31 days by default. A doctor who
walked away from a workstation without signing out left the patient records open to the next person at the
keyboard, and a stolen session cookie could be used for a long time.

### 5.2 Why it matters in healthcare

- **Shared and unattended workstations** are normal in clinics: ward computers, examination rooms and reception
  desks are used by several people, and clinicians are often called away mid-task.
- **Patient data is a special category** under GDPR Article 9; Article 32 requires appropriate technical measures,
  and ending unattended sessions is one of the most common.
- **US HIPAA Security Rule** lists "automatic logoff" as an access control specification
  (45 CFR 164.312(a)(2)(iii)): electronic procedures that terminate a session after a predetermined time of
  inactivity. It is "addressable": it must be implemented, or an equivalent measure documented, where reasonable.
- **ISO 27799** (information security in health, based on ISO/IEC 27002) covers secure log-on and the ending of
  inactive sessions as part of access control.

### 5.3 Industry practice

| Source | Guidance |
|---|---|
| NIST SP 800-63B-4 (2025), session management | Two limits: an inactivity timeout and an overall timeout after authentication. Session activity resets the inactivity timeout; when either expires, the session is terminated. The application may warn before. |
| NIST SP 800-63B-4, AAL2 | Overall timeout should be no more than 24 hours; inactivity timeout no more than 1 hour |
| NIST SP 800-63B (previous version), AAL2 | 12 hours overall, 30 minutes inactivity; still widely used, e.g. by identity providers |
| OWASP Session Management Cheat Sheet | Idle timeouts of 15 to 30 minutes for low-risk applications, 2 to 5 minutes for high-value ones |

The application uses the stricter values of the previous NIST version: **30 minutes** inactivity and **12 hours**
overall. A clinic could choose a shorter inactivity limit (e.g. 15 minutes); both are constants in `app.py`.

### 5.4 Applied fix

| Part | Where | What it does |
|---|---|---|
| Limits | `SESSION_IDLE_SECONDS`, `SESSION_MAX_SECONDS` | 30 minutes and 12 hours, in one place |
| Clock | `epoch()` | Returns the current time; a function of its own so tests can replace it |
| Sign-in | `login()` | Stores `login_at` and `last_seen` in the session |
| Every request | `load_user()` | Signs the doctor out if more than 30 minutes have passed since `last_seen` or more than 12 hours since `login_at`, and shows "Your session has expired. Please sign in again."; otherwise updates `last_seen` |

Design decisions:

- **Both limits are checked on the server** on every request, so they cannot be avoided by keeping a browser tab
  open or by copying the cookie. The session cookie is signed, so `login_at` and `last_seen` cannot be changed by
  the browser (this depends on a secret `SECRET_KEY`, see section 5.6).
- **Activity resets only the inactivity timer.** The overall limit forces a new sign-in every 12 hours, even for
  an active session.
- **A session without these times counts as expired**, for example a session created before this change. The
  same rule as for `session_version`: what cannot be verified is not trusted.

### 5.5 Testing approach

Waiting 30 minutes or 12 hours in a test is impractical, and real time makes tests slow and unreliable. The tests
replace `epoch()` with a **fake clock** (a stub, see `TESTING.md` section 2.7) and move it forward. They sign in
through the real login form, so the times are stored exactly as in normal use.

| Test | Scenario | Expected |
|---|---|---|
| `test_session_stays_open_within_idle_limit` | Signed in, 29 minutes without activity | Still signed in |
| `test_session_ends_after_idle_limit` | Signed in, 31 minutes without activity | Redirected to the login page with the expiry message |
| `test_activity_keeps_the_session_open` | A request every 20 minutes for 2 hours | Signed in the whole time |
| `test_session_ends_after_absolute_limit_even_when_active` | A request every 20 minutes for 12 hours 20 minutes | Signed out despite the activity |
| `test_session_without_login_time_is_not_accepted` | A session without `login_at` and `last_seen` | Not accepted |

The first and third tests guard against signing people out too early. All five were written first and failed
(the clock function did not exist yet); all pass after the change. The test helper `logged_in_client` now creates
sessions with both times, like a real sign-in; without that, every test using it would have been signed out.

### 5.6 Remaining risks

- **No warning before the session ends.** NIST allows an alert before termination; a doctor typing a long entry
  for more than 30 minutes without saving loses the unsaved input. A warning dialog would need JavaScript.
- **The protection depends on a secret `SECRET_KEY`.** With the public default key, a session cookie with any
  times could be forged. The key must be set on every real server (fixed, see section 6).
- **The limits are the same for every user and device.** Shorter limits for shared workstations would need a
  setting per device or role.
- **The session is stored only in the browser cookie.** An expired cookie can stay in the browser, but the server
  rejects it. Ending a single session from the server is only possible through `session_version` (password reset).

---

## 6. Secret key for signed session cookies

### 6.1 What the secret key is and how it works

Flask keeps the session (who is signed in, `session_version`, the session times, the CSRF token) in a cookie in
the browser, not on the server. To stop the browser from changing it, Flask **signs** the cookie: it calculates a
signature (an HMAC) from the cookie content and `SECRET_KEY`, and appends it. On every request, Flask recalculates
the signature; if the content was changed, the signatures do not match and the cookie is discarded.

- The content is **signed, not encrypted**: anyone can read it (it is only encoded), but nobody can change it
  without the key. The session therefore holds no secrets, only identifiers and times.
- The protection rests entirely on the key being **secret**. Whoever knows the key can create a valid cookie
  with any content.

### 6.2 Security gap

`app.py` used `os.environ.get("SECRET_KEY", "dev-only-change-me")`. When the variable was not set (the normal
case for every team member and for the demo), the key was the text `dev-only-change-me`, which is in the public
code. An attacker could therefore sign their own cookie, for example `{"doctor_id": 1, "session_version": 0}`,
and be signed in as that doctor **without a password**. The same applies to every security feature stored in
the session: the session time limits (section 5) and the logout after a password reset (`session_version`)
could be bypassed with forged values.

### 6.3 Why it matters in healthcare

A forged session gives full access to a doctor's patient records: read, change, delete. This is unauthorised
access to special-category data (GDPR Articles 9 and 32). Unlike a guessed password, it needs no interaction with
the victim and leaves no failed login attempts. Keeping secrets out of the source code is a basic requirement of
OWASP and of ISO 27799 (cryptographic key management).

### 6.4 Industry practice

- **Never put a real key in the code or the repository.** Flask's documentation asks for a long random key,
  generated for example with `secrets.token_hex()`.
- **Production servers set the key in the environment** (or a secrets manager), outside the code, so it survives
  restarts and can be changed without changing the code.
- **Without a configured key, fail safe:** use a random key rather than a known one.

### 6.5 Applied fix

| Part | Where | What it does |
|---|---|---|
| Key choice | `secret_key_from(environ)` | Returns `SECRET_KEY` from the environment if set; otherwise a new random key (`secrets.token_hex(32)`, 64 hexadecimal characters) |
| Configuration | `app.config` | `SECRET_KEY=secret_key_from(os.environ)` |

Design decisions:

- **Two approaches were compared**: a new random key at every start, and a random key saved in a local file so it
  survives restarts. The team chose the first: it is simpler, there is no file that holds a secret, and it is
  equally secure. Trade-off: without the environment variable, every restart of the app signs everyone out.
- **The environment variable wins.** A real server sets `SECRET_KEY`, so sessions survive restarts there.
- **The function receives the environment as a parameter**, so tests can pass a fake environment.

### 6.6 Testing approach

| Test | Idea | Before fix | After fix |
|---|---|---|---|
| `test_secret_key_from_environment_is_used` | A set `SECRET_KEY` is used unchanged | Fail (no function) | Pass |
| `test_secret_key_is_random_when_not_set` | Without the variable, the key is long, not the public text, and different at every start | Fail (no function) | Pass |
| `test_app_does_not_use_the_public_default_secret_key` | The running app does not use `dev-only-change-me` | Fail (it did) | Pass |

All three were written first and failed; the last one showed the gap directly
(`assert 'dev-only-change-me' != 'dev-only-change-me'`).

**Attack simulation (manual, `TESTING.md` 6.10):** a cookie signed with the public key, containing only a doctor id,
was placed in the browser. With the old code the patient list of that doctor opened without a password; with the
fix the browser is sent to the login page.

### 6.7 Remaining risks

- **A restart signs everyone out** when `SECRET_KEY` is not set (accepted trade-off, see 6.5).
- **The cookie content is readable.** It must never hold secrets or patient data; today it holds only identifiers,
  times and the CSRF token.
- **Several server processes** would each generate a different key. A deployment with more than one process must
  set `SECRET_KEY`.
- **Old cookies** signed with the public key: still valid in the history of anyone who saw the code, but rejected by
  the fixed app.

---

## 7. Email links in the server console

### 7.1 Security gap

`send_mail()` printed every email in full to the server console before sending it, in both modes:

```
=== MAIL to doctor@example.com :: Reset your EHR password
... http://127.0.0.1:5000/reset/<token> ...
===========
```

In real email mode the same link also went to the inbox. Anyone who could read the console output therefore had
every confirmation and reset link: someone looking at the screen or a screenshot, a screen share during the demo,
or, on a server, anyone with access to the log files. A reset link is valid for one hour and sets a new password
without the old one, so reading the console was enough to take over a doctor's account. The console also showed
which email addresses are registered, which undid the protection against account enumeration (sections 1 and 3).

### 7.2 Why it matters in healthcare

A reset link is a credential: it gives the same access as the password. Taking over a doctor's account gives access
to that doctor's patient records (GDPR Articles 9 and 32). Logs are kept longer and read by more people (administrators,
support, log services) than the application itself, so secrets in logs are a common cause of data breaches.

### 7.3 Industry practice

- **Never write secrets to logs:** passwords, session ids, access tokens and links that contain tokens
  (OWASP Logging Cheat Sheet).
- **Log the event, not the content:** for example "mail sent" with the subject, without the recipient's message.
- A development mode that prints emails to the console is common (for example Django's console email backend),
  but only when no real mail server is used.

### 7.4 Applied fix

| Mode | Console before | Console after |
|---|---|---|
| Demo mode (no `SMTP_HOST`) | full email with link | full email with link (unchanged: the console is the only place to see it, on this computer) |
| Real email mode, sent | full email with link | `Mail sent: <subject>` only |
| Real email mode, sending failed | full email with link, then `SMTP error: ...` | `SMTP error: ...` only; the local browser shows the demo box (section 2) |

The `print` of the full email moved from the start of `send_mail()` into the demo branch. In real email mode,
`Mail sent: <subject>` is printed only after the server accepted the message, so the console still shows that an
email went out, without the link and without the address.

### 7.5 Testing approach

| Test | Idea | Before fix | After fix |
|---|---|---|---|
| `test_real_email_mode_does_not_print_the_link` | With an SMTP server configured, the console contains neither the link nor the body | Fail | Pass |
| `test_demo_mode_still_prints_the_link` | Without SMTP, the console still shows the full email with the link | Pass | Pass (guard against over-correction) |

The real mail server is replaced by `FakeSMTP`, a stand-in class that accepts the connection, `starttls()`,
`login()` and the message without any network. pytest's `capsys` captures everything printed to the console,
and the test checks that the reset link does not appear in it. Manual check: `TESTING.md` 6.11.

### 7.6 Remaining risks

- **Demo mode still prints the link.** This is intended for offline use on the developer's own computer;
  a deployed system must configure SMTP (see 2.5).
- **The SMTP login check** in the README (section 3.4) can print a line starting with `send: 'AUTH`, which contains
  the encoded app password. It must not be shared (README, section 3).
- **Error messages** from the mail server (`SMTP error: ...`) are printed unchanged. They do not contain the email,
  but may contain the server name and the user name.

---

## 8. Redirect after login (open redirect)

### 8.1 What `?next=` does

A visitor who opens a protected page without being signed in is sent to the login page, and the page they
wanted is remembered in the address: `/login?next=/patients/7`. After signing in, the app redirects there.
This is convenient and common, but the value comes from the link, and anyone can write a link.

### 8.2 Security gap

The check accepted every value that starts with `/` but not with `//`, because a browser reads `//host` as
"another website" (RFC 3986, network-path reference). Two values passed the check anyway:

| `?next=` | What the check saw | What the browser received | Effect |
|---|---|---|---|
| `/%09/evil.example` | `/`, tab, `/evil.example`: not `//`, accepted | the tab removed (URL standard): `//evil.example` | redirect to another website |
| `/%0A/evil.example` | `/`, newline, ...: accepted | a newline is not allowed in an HTTP header | login crashed with HTTP 500 |
| `/%5Cevil.example` | `/\evil.example`: accepted | Flask encodes the backslash, the browser stays on the site | not exploitable today |

The cause: the check looked at the text **before** the tab was removed, the browser used it **after**.
Finding 8 in `FIXES.md` assumed the backslash was the gap; testing showed that the tab was.

### 8.3 Why it matters in healthcare

An attacker sends a doctor a link to the **real** login page with a foreign destination, for example
"Your session has expired, please sign in again". The doctor checks the address (correct), signs in on the real
page, and is redirected to a copy of the login page that says "Wrong password". The second password entry goes
to the attacker, who then has access to health data (GDPR Article 9). An open redirect makes phishing
convincing because it abuses the trust in the real address.

### 8.4 Industry practice

- **Allow only known destinations:** relative paths on the same site, or a fixed list of pages
  (OWASP Unvalidated Redirects and Forwards Cheat Sheet).
- **Check the value the browser will use:** reject characters that browsers remove or interpret
  (tab, newline, backslash) instead of trying to predict the cleanup.
- **Safe default:** if the destination is not allowed, go to a fixed start page instead of showing an error.

### 8.5 Applied fix

New function `safe_next(nxt)`. The destination is used only if

1. it starts with exactly one `/` (a page on this site), and
2. it contains no backslash and no control character (ASCII 0 to 31 and 127, e.g. tab and newline).

Otherwise the doctor goes to the patient list. The doctor is signed in either way; only the destination changes.
The app itself creates `?next=` only from the requested path (`login_required`), so every value it produces
passes the check.

### 8.6 Testing approach

| Test | Cases | Before fix | After fix |
|---|---|---|---|
| `test_login_next_to_other_site_goes_to_patient_list` | double slash, full URL, tab, newline, backslash | tab, newline and backslash failed | Pass |
| `test_login_next_to_own_page_is_kept` | `/sus`, `/patients?q=Mueller` | Pass | Pass (guard against over-correction) |

The tests read the `Location` header of the redirect, i.e. exactly what the browser would receive.
Manual check with a harmless test domain: `TESTING.md` 6.12.

### 8.7 Remaining risks

- A full link to the app itself (`?next=https://<own server>/patients`) is also rejected; the doctor lands on
  the patient list. The app never creates such links.
- The app remembers only the path, not a search: after login, `/patients?q=Mueller` becomes `/patients`.
  This was already the case before the fix and is a usability point, not a security issue.

---

## 9. Image uploads: content instead of file ending

### 9.1 Security gap

Uploads were accepted by their **file ending** only (`.png`, `.jpg`, `.gif`, `.webp`). The ending is part of
the name and chosen by the uploader: an HTML page with JavaScript renamed to `photo.png` was accepted and stored.

### 9.2 Why it matters in healthcare

Patient images are opened by doctors in a signed-in session. A file that is not what it claims to be is a
classic way to bring active content into an application (OWASP: Unrestricted File Upload). Only real images
belong in a patient record.

### 9.3 Industry practice (OWASP File Upload Cheat Sheet)

| Layer | Purpose | In this app |
|---|---|---|
| Allow only a few types | small attack surface | yes (PNG, JPG, GIF, WEBP) |
| Check the content, not the name | a renamed file is detected | yes, this fix |
| Store under a random name, size limit | no overwriting, no huge files | yes |
| Re-encode the image (image rewriting) | removes hidden content and metadata (e.g. GPS in EXIF) | no, see 9.6 |
| Correct `Content-Type` and `X-Content-Type-Options: nosniff` | the browser never treats an upload as a web page | `Content-Type` yes (from the stored ending); `nosniff` no |

OWASP notes that blocking file endings alone is a weak protection, and that re-encoding reduces but does
not guarantee the removal of malicious content.

### 9.4 Applied fix

Every image format starts with fixed bytes, its "magic number":

| Format | First bytes |
|---|---|
| PNG | `89 50 4E 47 0D 0A 1A 0A` (`‰PNG...`) |
| JPEG | `FF D8 FF` |
| GIF | `GIF87a` or `GIF89a` |
| WEBP | `RIFF`, 4 bytes, `WEBP` |

New function `image_kind(head)` reads the first 12 bytes and returns the real format, or `None`.

- Not an image: the form shows "The file is not a valid PNG, JPG, GIF or WEBP image." Nothing is saved; on
  edit the old image stays.
- A real image is stored with the ending of its **content**: a JPEG named `.png` is saved as `.jpg`, so the
  browser always receives the correct type.
- After reading, the upload is set back to its start (`seek(0)`); otherwise the first 12 bytes would be
  missing from the saved file.

### 9.5 Testing approach

| Test | Idea | Before fix | After fix |
|---|---|---|---|
| `test_create_with_fake_png_shows_error` | HTML named `photo.png`: message, no record, no file | Fail | Pass |
| `test_edit_with_fake_png_keeps_old_image` | Same on edit: old image kept, fake not stored | Fail | Pass |
| `test_real_image_is_saved_with_ending_of_its_content` (5 cases) | PNG, JPG, GIF, WEBP and a JPEG named `.png` | JPEG named `.png` failed | Pass |

The real images are minimal byte sequences with the correct magic number; the four correct cases are the
guard that real images are not blocked. Manual check: `TESTING.md` 6.13.

### 9.6 Remaining risks

- Only the start of the file is checked. A specially built file can begin like an image and contain other
  content later (polyglot file). Re-encoding with an image library (Pillow) would remove it, together with EXIF
  metadata such as the GPS position of the camera (GDPR data minimisation).
- The `X-Content-Type-Options: nosniff` header is not set yet; it would stop browsers from guessing a type
  from the content.

---

## 10. Suggested password at registration (PR #32)

### 10.1 Security gap

The registration page suggests a strong password. The suggestion was built from a fixed pattern: two words from a
list of 12, a number from 10 to 99 and one of 7 symbols, for example `Cedar-Willow-42!`. It met all password rules,
but there were only 12 x 12 x 90 x 7 = **90,720** possible suggestions (about 2^16.5). The pattern is visible on
the page and in the code, so an attacker can list all of them. With a stolen database, trying 90,720 passwords
against one hash takes about 90 minutes at 60 ms per hash on a single processor core.

### 10.2 Applied fix

`suggest_password()` now builds a random 14-character password:

- one lower-case letter, one upper-case letter, one digit and one symbol (so every rule is met),
- 10 more characters from all 73 allowed characters,
- the positions are shuffled with `secrets.SystemRandom()`, so the four required characters are not always first.

This gives about 9.5 x 10^25 possible passwords (about **2^86**). The symbols exclude the underscore, because the
password rule does not count it as a symbol, and characters that could break the HTML attribute (`"`, `'`, `<`,
`>`, `\`, space). `secrets` is used instead of `random`, because `random` is predictable and not meant for security.

### 10.3 Testing approach

`tests/test_password_suggestion.py` checks 500 suggestions per test: length 14, all character types, accepted by
`password_problems()`, no repeats and no word pattern, and no HTML-breaking characters (`TESTING.md` 5.8).

### 10.4 Remaining risks

The suggestion is optional; a doctor can still choose a weaker password that meets the rules (10 characters,
four character types). Checking new passwords against lists of leaked passwords (NIST SP 800-63B) is not implemented.

---

## 11. Dependency versions (PR #33)

### 11.1 Security gap

`requirements.txt` listed `Flask-Limiter` without any version and `Flask` without an upper limit. `pip install -r
requirements.txt` always installs the newest release, so a future major version could change the API and
silently break rate limiting (sections 3 and 4) on a teammate's computer or on demo day, without any code change.

### 11.2 Industry practice

Known and tested versions for every dependency (OWASP Top 10: Vulnerable and Outdated Components). Applications
usually allow bug-fix and minor releases but block new major versions, which may contain breaking changes.

### 11.3 Applied fix

| Package | Tested with | Allowed |
|---|---|---|
| Flask | 3.1.3 | `>=3.1,<4` |
| Flask-Limiter | 4.1.1 | `>=4.1,<5` |

### 11.4 Remaining risks

Indirect dependencies (Werkzeug, `limits` and others) are not pinned. A full lock file (`pip freeze`) and
automatic vulnerability alerts (e.g. GitHub Dependabot) would close this gap. The test tools (pytest, ruff) are
installed separately and are not listed.

---

## 12. References (all sections)

- OWASP Web Security Testing Guide, Testing for Account Enumeration and Guessable User Account:
  https://owasp.org/www-project-web-security-testing-guide/latest/4-Web_Application_Security_Testing/03-Identity_Management_Testing/04-Testing_for_Account_Enumeration_and_Guessable_User_Account
- OWASP Authentication Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html
- Django ticket #20760, timing difference between existing and nonexistent users: https://code.djangoproject.com/ticket/20760
- EU GDPR (Regulation 2016/679), Articles 9, 25 and 32: https://gdpr-info.eu/
- ISO 27799:2025, Health informatics - Information security controls in health based on ISO/IEC 27002: https://www.iso.org/standard/84647.html
- NIST SP 800-63B-4, Digital Identity Guidelines: Authentication and Authenticator Management (2025): https://pages.nist.gov/800-63-4/sp800-63b.html
- NIST SP 800-63B-4, session management (inactivity and overall timeout): https://pages.nist.gov/800-63-4/sp800-63b/session
- OWASP Session Management Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html
- US HIPAA Security Rule, 45 CFR 164.312(a)(2)(iii), automatic logoff: https://www.law.cornell.edu/cfr/text/45/164.312
- Flask documentation, configuration: SECRET_KEY: https://flask.palletsprojects.com/en/stable/config/#SECRET_KEY
- OWASP Secrets Management Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html
- OWASP Logging Cheat Sheet (data to exclude from logs): https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html
- Django documentation, console email backend: https://docs.djangoproject.com/en/stable/topics/email/#console-backend
- OWASP Unvalidated Redirects and Forwards Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Unvalidated_Redirects_and_Forwards_Cheat_Sheet.html
- RFC 3986, Uniform Resource Identifier, section 4.2 (relative references): https://www.rfc-editor.org/rfc/rfc3986#section-4.2
- WHATWG URL Standard (removal of tab and newline): https://url.spec.whatwg.org/
- OWASP File Upload Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
- OWASP Top 10 (2021), A06 Vulnerable and Outdated Components: https://owasp.org/Top10/A06_2021-Vulnerable_and_Outdated_Components/
- Python documentation, `secrets` module: https://docs.python.org/3/library/secrets.html

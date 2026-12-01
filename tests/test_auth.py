"""
Tests for login, registration and password reset.
Run:  python -m pytest tests/test_auth.py -v
"""

import re
import sqlite3
import pytest


from werkzeug.security import generate_password_hash

from test_crud import (
    app,
    CSRF,
    make_doctor,
    anon_client,
    rows,
    doc_a,
)  # reuse helpers from test_crud.py
import app as ehr


# ------------------------------------------------------------------ AUTH
def test_login_wrong_password(app):
    make_doctor(app, "dra")
    c = anon_client(app)
    r = c.post("/login", data={"_csrf": CSRF, "username": "dra", "password": "wrong"})
    assert r.status_code == 200
    assert b"Wrong username or password" in r.data
    with c.session_transaction() as s:
        assert "doctor_id" not in s


# ------------------------------------------------------------------ REGISTER
def test_register_username_different_case_rejected(app):
    make_doctor(app, "dra")  # existing doctor "dra"
    c = anon_client(app)
    pw = "Strong-Pass-2026!"
    c.post(
        "/register",
        data={
            "_csrf": CSRF,
            "full_name": "Dr Copy",
            "username": "DrA",
            "email": "other@test.de",
            "password": pw,
            "password2": pw,
        },
    )
    assert len(rows(app, "SELECT * FROM doctors")) == 1  # still only ONE doctor


# ------------------------------------------------------------------ LOGIN
def test_login_username_any_case(app):
    make_doctor(app, "dra")  # password is "x" (see make_doctor)
    c = anon_client(app)
    r = c.post("/login", data={"_csrf": CSRF, "username": "DRA", "password": "x"})
    assert r.status_code == 302  # successful login → redirect
    with c.session_transaction() as s:
        assert "doctor_id" in s  # logged in


# ------------------------------------------------------------------ FORGOT PASSWORD
def test_forgot_same_message_for_known_and_unknown_email(app, monkeypatch):
    monkeypatch.setattr(
        ehr, "send_mail", lambda to, subject, body: True
    )  # pretend an email server works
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
    assert (
        b"If this address is registered" in known
    )  # registered email: generic message
    assert (
        b"If this address is registered" in unknown
    )  # unknown email: same generic message
    assert b"dra@test.de" not in known  # the address is not confirmed on screen


REMOTE = {"REMOTE_ADDR": "203.0.113.5"}  # pretend the browser is on another computer


def test_forgot_demo_link_hidden_for_remote_request(app):
    make_doctor(app, "dra")
    r = anon_client(app).post(
        "/forgot",
        data={"_csrf": CSRF, "email": "dra@test.de"},
        environ_base=REMOTE,
        follow_redirects=True,
    )
    assert b"/reset/" not in r.data  # no reset link on screen
    assert b"If this address is registered" in r.data  # still the neutral message


def test_forgot_demo_link_shown_for_local_request(app):
    make_doctor(app, "dra")
    r = anon_client(app).post(
        "/forgot", data={"_csrf": CSRF, "email": "dra@test.de"}, follow_redirects=True
    )
    assert b"/reset/" in r.data  # on this computer: demo link still shown


# ------------------------------------------------------------------ TEST REGISTER DEMO LINK
def test_register_demo_link_hidden_for_remote_request(app):
    pw = "Strong-Pass-2026!"
    r = anon_client(app).post(
        "/register",
        data={
            "_csrf": CSRF,
            "full_name": "Dr B",
            "username": "drb",
            "email": "drb@test.de",
            "password": pw,
            "password2": pw,
        },
        environ_base=REMOTE,
        follow_redirects=True,
    )
    assert b"/confirm/" not in r.data  # no confirmation link on screen


# ------------------------------------------------------------------ TEST Time-consuming password hash check is always done, even for unknown users
def count_hash_checks(monkeypatch):
    """Replace check_password_hash with a wrapper that records every call."""
    calls = []
    real = ehr.check_password_hash
    monkeypatch.setattr(
        ehr, "check_password_hash", lambda h, p: calls.append(h) or real(h, p)
    )
    return calls


def test_login_unknown_user_still_checks_a_password_hash(app, monkeypatch):
    calls = count_hash_checks(monkeypatch)
    anon_client(app).post(
        "/login", data={"_csrf": CSRF, "username": "nobody", "password": "x"}
    )
    assert len(calls) == 1  # the slow check ran, even though the user doesn't exist


def test_login_existing_user_checks_password_hash_once(app, monkeypatch):
    make_doctor(app, "dra")
    calls = count_hash_checks(monkeypatch)
    anon_client(app).post(
        "/login", data={"_csrf": CSRF, "username": "dra", "password": "wrong"}
    )
    assert len(calls) == 1  # exactly once, not twice


def test_dummy_hash_uses_same_method_as_real_hashes():
    assert ehr.DUMMY_HASH.split("$")[0] == generate_password_hash("x").split("$")[0]


# ------------------------------------------------------------------ TEST UNCONFIRMED ACCOUNT
def test_unconfirmed_account_wrong_password_gets_generic_message(app):
    con = sqlite3.connect(app.config["DATABASE"])  # make an UNconfirmed doctor
    con.execute(
        "INSERT INTO doctors(username,email,full_name,password_hash,confirmed,created_at) "
        "VALUES('drnew','drnew@test.de','Dr New',?,0,'2026-01-01')",
        (generate_password_hash("x"),),
    )
    con.commit()
    con.close()
    r = anon_client(app).post(
        "/login", data={"_csrf": CSRF, "username": "drnew", "password": "wrong"}
    )
    assert b"Wrong username or password" in r.data  # same as for an unknown user
    assert b"confirm your email" not in r.data  # does not reveal the account


# ------------------------------------------------------------------ EMAIL IN THE SERVER CONSOLE
# Confirmation and reset links work like keys to an account. On a real server the console output ends up in
# log files, so in real email mode the link must never be printed. In demo mode (no mail server) the console
# is the intended way to see the email on your own computer, so the full text stays.
RESET_LINK = "http://localhost/reset/SECRET-TOKEN-123"
MAIL_BODY = (
    f"Hello Dr. Test,\n\nreset your password:\n{RESET_LINK}\n\nValid for 1 hour."
)


class FakeSMTP:
    """Stands in for smtplib.SMTP: accepts everything, sends nothing."""

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        pass


def test_real_email_mode_does_not_print_the_link(app, monkeypatch, capsys):
    app.config.update(SMTP_HOST="smtp.example.test", SMTP_USER="", SMTP_PASS="")
    monkeypatch.setattr(ehr.smtplib, "SMTP", FakeSMTP)
    assert (
        ehr.send_mail("dr.test@example.com", "Reset your EHR password", MAIL_BODY)
        is True
    )
    out = capsys.readouterr().out
    assert "SECRET-TOKEN-123" not in out  # no reset link in the log
    assert (
        "dr.test@example.com" not in out
    )  # no email address either (data minimisation)
    assert "Reset your EHR password" in out  # a short note that a mail was sent is fine


def test_demo_mode_still_prints_the_link(app, capsys):
    app.config.update(SMTP_HOST="")
    assert (
        ehr.send_mail("dr.test@example.com", "Reset your EHR password", MAIL_BODY)
        is False
    )
    assert (
        RESET_LINK in capsys.readouterr().out
    )  # the demo still shows the full email on this computer


# ------------------------------------------------------------------ RATE LIMITING & TIMING
def test_rate_limiting_login(app):
    c = anon_client(app)
    # Try to log in 5 times (this is allowed)
    for _ in range(5):
        c.post(
            "/login", data={"_csrf": CSRF, "username": "hacker", "password": "wrong"}
        )

    # The 6th time should be blocked with a 429 Too Many Requests error
    r = c.post(
        "/login", data={"_csrf": CSRF, "username": "hacker", "password": "wrong"}
    )
    assert r.status_code == 429
    assert b"Too many attempts" in r.data


def test_rate_limiting_forgot(app):
    c = anon_client(app)
    for _ in range(5):
        c.post("/forgot", data={"_csrf": CSRF, "email": "hacker@test.de"})

    r = c.post("/forgot", data={"_csrf": CSRF, "email": "hacker@test.de"})
    assert r.status_code == 429
    assert b"Too many attempts" in r.data


# session reset after update
def test_reset_logs_out_session_without_version(app, doc_a):
    """A session from before the update (no session_version) must also end after a reset."""
    con = sqlite3.connect(app.config["DATABASE"])
    con.execute("UPDATE doctors SET session_version = session_version + 1")
    con.commit()
    con.close()
    r = doc_a.get("/patients")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


# ------------------------------------------------------------------ OPENING LOGIN/FORGOT PAGES IS NOT LIMITED
def test_opening_login_and_forgot_pages_is_not_limited(app):
    """Only failed attempts (POST) count; just opening the pages (GET) must never be blocked."""
    c = anon_client(app)
    for _ in range(10):
        assert c.get("/login").status_code == 200
        assert c.get("/forgot").status_code == 200


# -------------------------------------------------- REGISTER SAME MESSAGE FOR NEW AND EXISTING EMAIL
def register_from_remote(app, username, email):
    """Register from another computer (so no demo link) and return the messages shown."""
    pw = "Strong-Pass-2026!"
    r = anon_client(app).post(
        "/register",
        environ_base=REMOTE,
        follow_redirects=True,
        data={
            "_csrf": CSRF,
            "full_name": "Test Doctor",
            "username": username,
            "email": email,
            "password": pw,
            "password2": pw,
        },
    )
    html = r.get_data(as_text=True).replace(
        email, "EMAIL"
    )  # compare without the address
    return re.findall(r'class="alert alert-(\w+)[^"]*"[^>]*>([^<]*)<', html)


def test_register_same_message_for_new_and_existing_email(app):
    make_doctor(app, "existing")  # owns existing@test.de
    new = register_from_remote(app, "newuser1", "new@test.de")
    taken = register_from_remote(app, "newuser2", "existing@test.de")
    assert new == taken
    assert (
        len(rows(app, "SELECT * FROM doctors WHERE email='existing@test.de'")) == 1
    )  # no second account

# Hashing a password is deliberately slow (about 60 ms). If only new emails were hashed,
# a fast answer would reveal that an email is already registered (timing side channel).
# A spy counts the hash calls, so the test does not depend on measuring time.
def count_hash_creations(monkeypatch):
    """Replace generate_password_hash with a wrapper that records every call."""
    calls = []
    real = ehr.generate_password_hash
    monkeypatch.setattr(
        ehr, "generate_password_hash", lambda pw: calls.append(pw) or real(pw)
    )
    return calls


def test_register_existing_email_still_computes_a_password_hash(app, monkeypatch):
    make_doctor(app, "existing")  # owns existing@test.de
    calls = count_hash_creations(monkeypatch)
    register_from_remote(app, "newuser", "existing@test.de")
    assert len(calls) == 1  # same slow work as for a new email


def test_register_new_email_computes_password_hash_once(app, monkeypatch):
    calls = count_hash_creations(monkeypatch)
    register_from_remote(app, "newuser", "new@test.de")
    assert len(calls) == 1  # exactly once, not twice
# ------------------------------------------------------------------ SECRET KEY
# The session cookie is signed with SECRET_KEY. A key that is public (written in the code) would let anyone
# sign their own cookie, e.g. doctor_id=1 with fresh login times. The app must never use such a key.
PUBLIC_DEFAULT = "dev-only-change-me"


def test_secret_key_from_environment_is_used():
    assert (
        ehr.secret_key_from({"SECRET_KEY": "set-by-the-server"}) == "set-by-the-server"
    )


def test_secret_key_is_random_when_not_set():
    first = ehr.secret_key_from({})
    second = ehr.secret_key_from({})  # like a second start of the app
    assert len(first) >= 32 and first != PUBLIC_DEFAULT
    assert first != second  # a new, unpredictable key at every start


def test_app_does_not_use_the_public_default_secret_key():
    assert ehr.app.config["SECRET_KEY"] != PUBLIC_DEFAULT


# ------------------------------------------------------------------ SESSION TIME LIMITS
# Signed out after 30 minutes without activity (idle) and 12 hours after signing in (absolute),
# following NIST SP 800-63B and OWASP. The tests move a fake clock (ehr.epoch) instead of waiting.
MIN = 60


@pytest.fixture
def clock(monkeypatch):
    """A clock the test can move forward: clock.now += 31 * MIN."""

    class Clock:
        now = 1_000_000.0

    c = Clock()
    monkeypatch.setattr(ehr, "epoch", lambda: c.now)
    return c


def signed_in(app, clock):
    """Sign in through the real login form, at the current fake time."""
    make_doctor(app, "timer")
    c = anon_client(app)
    r = c.post("/login", data={"_csrf": CSRF, "username": "timer", "password": "x"})
    assert r.status_code == 302 and "/patients" in r.headers["Location"]
    return c


def is_signed_in(c):
    return c.get("/patients").status_code == 200


def test_session_stays_open_within_idle_limit(app, clock):
    c = signed_in(app, clock)
    clock.now += 29 * MIN
    assert is_signed_in(c)


def test_session_ends_after_idle_limit(app, clock):
    c = signed_in(app, clock)
    clock.now += 31 * MIN
    r = c.get("/patients", follow_redirects=True)
    assert "/login" in r.request.path
    assert "Your session has expired" in r.get_data(as_text=True)


def test_activity_keeps_the_session_open(app, clock):
    c = signed_in(app, clock)
    for _ in range(6):  # active every 20 minutes for 2 hours
        clock.now += 20 * MIN
        assert is_signed_in(c)


def test_session_ends_after_absolute_limit_even_when_active(app, clock):
    c = signed_in(app, clock)
    for _ in range(36):  # active every 20 minutes for 12 hours
        clock.now += 20 * MIN
        is_signed_in(c)
    clock.now += 20 * MIN  # 12 h 20 min after signing in
    assert not is_signed_in(c)


def test_session_without_login_time_is_not_accepted(app, clock):
    """A session from before this change (no login time) must not stay open forever."""
    make_doctor(app, "old")
    c = app.test_client()
    with c.session_transaction() as s:
        s["doctor_id"] = 1
        s["_csrf"] = CSRF
    assert not is_signed_in(c)

# ------------------------------------------------------------------ REDIRECT AFTER LOGIN (?next=)
# After login the app goes to the page in ?next=. Only pages on this site are allowed,
# otherwise a link to the real login page could send the doctor to a fake site.
def login_with_next(app, nxt):
    """Sign in through /login?next=<nxt> and return where the app sends the browser."""
    ehr.limiter.reset()  # many logins in a row: start the rate limit from zero
    make_doctor(app, "dra")  # password is "x"
    c = anon_client(app)
    r = c.post(
        "/login?next=" + nxt,
        data={"_csrf": CSRF, "username": "dra", "password": "x"},
    )
    assert r.status_code == 302
    return r.headers["Location"]


@pytest.mark.parametrize(
    "nxt",
    [
        "//evil.example",  # another site, without "https:"
        "https://evil.example",  # another site
        "/%09/evil.example",  # tab: dropped, so "/<tab>/evil" becomes "//evil"
        "/%0A/evil.example",  # newline: not allowed in a header, crashed with 500
        "/%5Cevil.example",  # backslash: some browsers read "/\" like "//"
    ],
    ids=["double-slash", "full-url", "tab", "newline", "backslash"],
)
def test_login_next_to_other_site_goes_to_patient_list(app, nxt):
    assert login_with_next(app, nxt) == "/patients"


@pytest.mark.parametrize(
    "nxt", ["/sus", "/patients?q=Mueller"], ids=["page", "page-with-query"]
)
def test_login_next_to_own_page_is_kept(app, nxt):
    assert login_with_next(app, nxt) == nxt
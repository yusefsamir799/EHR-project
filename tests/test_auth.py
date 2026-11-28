"""
Tests for login, registration and password reset.
Run:  python -m pytest tests/test_auth.py -v
"""
import re
import sqlite3

from werkzeug.security import generate_password_hash

from test_crud import app, CSRF, make_doctor, anon_client, rows, doc_a   # reuse helpers from test_crud.py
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
#------------------------------------------------------------------ REGISTER    
def test_register_username_different_case_rejected(app):
    make_doctor(app, "dra")                                  # existing doctor "dra"
    c = anon_client(app)
    pw = "Strong-Pass-2026!"
    c.post("/register", data={"_csrf": CSRF, "full_name": "Dr Copy", "username": "DrA",
                              "email": "other@test.de", "password": pw, "password2": pw})
    assert len(rows(app, "SELECT * FROM doctors")) == 1      # still only ONE doctor        

#------------------------------------------------------------------ LOGIN
def test_login_username_any_case(app):
    make_doctor(app, "dra")                                   # password is "x" (see make_doctor)
    c = anon_client(app)
    r = c.post("/login", data={"_csrf": CSRF, "username": "DRA", "password": "x"})
    assert r.status_code == 302                               # successful login → redirect
    with c.session_transaction() as s:
        assert "doctor_id" in s                               # logged in    

#------------------------------------------------------------------ FORGOT PASSWORD
def test_forgot_same_message_for_known_and_unknown_email(app, monkeypatch):
    monkeypatch.setattr(ehr, "send_mail", lambda to, subject, body: True)   # pretend an email server works
    make_doctor(app, "dra")                                                  # registered email: dra@test.de
    c = anon_client(app)
    known = c.post("/forgot", data={"_csrf": CSRF, "email": "dra@test.de"}, follow_redirects=True).data
    unknown = c.post("/forgot", data={"_csrf": CSRF, "email": "nobody@test.de"}, follow_redirects=True).data
    assert b"If this address is registered" in known       # registered email: generic message
    assert b"If this address is registered" in unknown     # unknown email: same generic message
    assert b"dra@test.de" not in known                     # the address is not confirmed on screen


REMOTE = {"REMOTE_ADDR": "203.0.113.5"}     # pretend the browser is on another computer


def test_forgot_demo_link_hidden_for_remote_request(app):
    make_doctor(app, "dra")
    r = anon_client(app).post("/forgot", data={"_csrf": CSRF, "email": "dra@test.de"},
                              environ_base=REMOTE, follow_redirects=True)
    assert b"/reset/" not in r.data                       # no reset link on screen
    assert b"If this address is registered" in r.data    # still the neutral message


def test_forgot_demo_link_shown_for_local_request(app):
    make_doctor(app, "dra")
    r = anon_client(app).post("/forgot", data={"_csrf": CSRF, "email": "dra@test.de"},
                              follow_redirects=True)
    assert b"/reset/" in r.data                           # on this computer: demo link still shown

#------------------------------------------------------------------ TEST REGISTER DEMO LINK
def test_register_demo_link_hidden_for_remote_request(app):
    pw = "Strong-Pass-2026!"
    r = anon_client(app).post("/register", data={"_csrf": CSRF, "full_name": "Dr B", "username": "drb",
                              "email": "drb@test.de", "password": pw, "password2": pw},
                              environ_base=REMOTE, follow_redirects=True)
    assert b"/confirm/" not in r.data                     # no confirmation link on screen


#------------------------------------------------------------------ TEST Time-consuming password hash check is always done, even for unknown users
def count_hash_checks(monkeypatch):
    """Replace check_password_hash with a wrapper that records every call."""
    calls = []
    real = ehr.check_password_hash
    monkeypatch.setattr(ehr, "check_password_hash", lambda h, p: calls.append(h) or real(h, p))
    return calls


def test_login_unknown_user_still_checks_a_password_hash(app, monkeypatch):
    calls = count_hash_checks(monkeypatch)
    anon_client(app).post("/login", data={"_csrf": CSRF, "username": "nobody", "password": "x"})
    assert len(calls) == 1                     # the slow check ran, even though the user doesn't exist


def test_login_existing_user_checks_password_hash_once(app, monkeypatch):
    make_doctor(app, "dra")
    calls = count_hash_checks(monkeypatch)
    anon_client(app).post("/login", data={"_csrf": CSRF, "username": "dra", "password": "wrong"})
    assert len(calls) == 1                     # exactly once, not twice


def test_dummy_hash_uses_same_method_as_real_hashes():
    assert ehr.DUMMY_HASH.split("$")[0] == generate_password_hash("x").split("$")[0]    
#------------------------------------------------------------------ TEST UNCONFIRMED ACCOUNT
def test_unconfirmed_account_wrong_password_gets_generic_message(app):
    con = sqlite3.connect(app.config["DATABASE"])                       # make an UNconfirmed doctor
    con.execute("INSERT INTO doctors(username,email,full_name,password_hash,confirmed,created_at) "
                "VALUES('drnew','drnew@test.de','Dr New',?,0,'2026-01-01')", (generate_password_hash("x"),))
    con.commit()
    con.close()
    r = anon_client(app).post("/login", data={"_csrf": CSRF, "username": "drnew", "password": "wrong"})
    assert b"Wrong username or password" in r.data                       # same as for an unknown user
    assert b"confirm your email" not in r.data                           # does not reveal the account    
 #------------------------------------------------------------------ RATE LIMITING & TIMING
def test_rate_limiting_login(app):
    c = anon_client(app)
    # Try to log in 5 times (this is allowed)
    for _ in range(5):
        c.post("/login", data={"_csrf": CSRF, "username": "hacker", "password": "wrong"})
    
    # The 6th time should be blocked with a 429 Too Many Requests error
    r = c.post("/login", data={"_csrf": CSRF, "username": "hacker", "password": "wrong"})
    assert r.status_code == 429
    assert b"Too many attempts" in r.data

def test_rate_limiting_forgot(app):
    c = anon_client(app)
    for _ in range(5):
        c.post("/forgot", data={"_csrf": CSRF, "email": "hacker@test.de"})
        
    r = c.post("/forgot", data={"_csrf": CSRF, "email": "hacker@test.de"})
    assert r.status_code == 429
    assert b"Too many attempts" in r.data   

#session reset after update
def test_reset_logs_out_session_without_version(app, doc_a):
    """A session from before the update (no session_version) must also end after a reset."""
    con = sqlite3.connect(app.config["DATABASE"])
    con.execute("UPDATE doctors SET session_version = session_version + 1")
    con.commit()
    con.close()
    r = doc_a.get("/patients")
    assert r.status_code == 302 and "/login" in r.headers["Location"]    
#------------------------------------------------------------------ OPENING LOGIN/FORGOT PAGES IS NOT LIMITED
def test_opening_login_and_forgot_pages_is_not_limited(app):
    """Only failed attempts (POST) count; just opening the pages (GET) must never be blocked."""
    c = anon_client(app)
    for _ in range(10):
        assert c.get("/login").status_code == 200
        assert c.get("/forgot").status_code == 200

#-------------------------------------------------- REGISTER SAME MESSAGE FOR NEW AND EXISTING EMAIL
def register_from_remote(app, username, email):
    """Register from another computer (so no demo link) and return the messages shown."""
    pw = "Strong-Pass-2026!"
    r = anon_client(app).post("/register", environ_base=REMOTE, follow_redirects=True, data={
        "_csrf": CSRF, "full_name": "Test Doctor", "username": username, "email": email,
        "password": pw, "password2": pw})
    html = r.get_data(as_text=True).replace(email, "EMAIL")       # compare without the address
    return re.findall(r'class="alert alert-(\w+)[^"]*"[^>]*>([^<]*)<', html)


def test_register_same_message_for_new_and_existing_email(app):
    make_doctor(app, "existing")                       # owns existing@test.de
    new = register_from_remote(app, "newuser1", "new@test.de")
    taken = register_from_remote(app, "newuser2", "existing@test.de")
    assert new == taken
    assert len(rows(app, "SELECT * FROM doctors WHERE email='existing@test.de'")) == 1   # no second account
# ------------------------------------------------------------------ SECRET KEY
# The session cookie is signed with SECRET_KEY. A key that is public (written in the code) would let anyone
# sign their own cookie, e.g. doctor_id=1 with fresh login times. The app must never use such a key.
PUBLIC_DEFAULT = "dev-only-change-me"


def test_secret_key_from_environment_is_used():
    assert ehr.secret_key_from({"SECRET_KEY": "set-by-the-server"}) == "set-by-the-server"


def test_secret_key_is_random_when_not_set():
    first = ehr.secret_key_from({})
    second = ehr.secret_key_from({})                  # like a second start of the app
    assert len(first) >= 32 and first != PUBLIC_DEFAULT
    assert first != second                            # a new, unpredictable key at every start


def test_app_does_not_use_the_public_default_secret_key():
    assert ehr.app.config["SECRET_KEY"] != PUBLIC_DEFAULT
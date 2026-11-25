"""
Tests for login, registration and password reset.
Run:  python -m pytest tests/test_auth.py -v
"""
from test_crud import app, CSRF, make_doctor, anon_client, rows   # reuse helpers from test_crud.py


# ------------------------------------------------------------------ AUTH
def test_login_wrong_password(app):
    make_doctor(app, "dra")                   
    c = anon_client(app)
    r = c.post("/login", data={"_csrf": CSRF, "username": "dra", "password": "wrong"})
    assert r.status_code == 200                  
    assert b"Wrong username or password" in r.data
    with c.session_transaction() as s:
        assert "doctor_id" not in s  
#    
def test_register_username_different_case_rejected(app):
    make_doctor(app, "dra")                                  # existing doctor "dra"
    c = anon_client(app)
    pw = "Strong-Pass-2026!"
    c.post("/register", data={"_csrf": CSRF, "full_name": "Dr Copy", "username": "DrA",
                              "email": "other@test.de", "password": pw, "password2": pw})
    assert len(rows(app, "SELECT * FROM doctors")) == 1      # still only ONE doctor        

#
def test_login_username_any_case(app):
    make_doctor(app, "dra")                                   # password is "x" (see make_doctor)
    c = anon_client(app)
    r = c.post("/login", data={"_csrf": CSRF, "username": "DRA", "password": "x"})
    assert r.status_code == 302                               # successful login → redirect
    with c.session_transaction() as s:
        assert "doctor_id" in s                               # logged in    
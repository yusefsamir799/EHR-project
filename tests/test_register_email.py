"""Registration: email format checks (issue #8).

The browser checks the email first (type="email" + pattern + small script).
These tests cover the part that must still work when the browser check is
skipped: the SERVER rejects a bad address and shows the message under the field.
Run:  python -m pytest tests/test_register_email.py -v
"""
import pytest

from test_crud import app, CSRF, anon_client, rows   # noqa: F401  (fixtures/helpers)

PW = "Strong-Pass-2026!"


def register(app, email):
    c = anon_client(app)
    return c.post("/register", data={"_csrf": CSRF, "full_name": "Dr Test", "username": "drtest",
                                     "email": email, "password": PW, "password2": PW})


# ---------------------------------------------------------------- rejected
@pytest.mark.parametrize("email", [
    pytest.param("name.surname1gmail.com", id="missing-at"),      # the case from the issue
    pytest.param("name@gmail", id="missing-domain-dot"),          # browsers accept this, our rule does not
    pytest.param("na me@gmail.com", id="space-in-address"),
    pytest.param("a@@gmail.com", id="double-at"),
    pytest.param("", id="empty"),
])
def test_bad_email_rejected_with_inline_message(app, email):
    r = register(app, email)
    assert r.status_code == 200                                    # form shown again, not a redirect
    assert b"is-invalid" in r.data                                 # email field is marked
    assert b"Enter a valid email address, like name@example.com." in r.data   # message under the field
    assert len(rows(app, "SELECT id FROM doctors")) == 0           # nothing was saved


def test_bad_email_keeps_other_input_but_not_passwords(app):
    r = register(app, "name.surname1gmail.com")
    assert b'value="drtest"' in r.data                             # username is kept
    assert PW.encode() not in r.data                               # passwords are never sent back


# ---------------------------------------------------------------- accepted
def test_valid_email_registers(app):
    r = register(app, "name.surname1@gmail.com")
    assert r.status_code == 302
    assert len(rows(app, "SELECT id FROM doctors")) == 1


# ---------------------------------------------------------------- browser hooks
def test_register_page_has_browser_validation_hooks(app):
    html = anon_client(app).get("/register").data
    assert b"data-validate" in html                                # picked up by app.js
    assert b'type="email"' in html and b"pattern=" in html         # same rule as the server
    assert b"is-invalid" not in html                               # page shows no error
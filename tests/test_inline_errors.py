"""Field errors are shown directly UNDER the field they belong to, not in a banner at the top.

How it works: a view collects errs = {field_name: message}; the template marks the input with
is-invalid and prints the message right below it (templates/_macros.html). These tests check
  1. the message text,
  2. its PLACEMENT (directly after its own field),
  3. that no red banner (alert-danger) is shown at the top,
  4. that nothing was saved when the input was invalid.
Messages that are not about a field (saved, signed out, link expired, ...) stay as banners.

Run:  python -m pytest tests/test_inline_errors.py -v

Note: the login and forgot-password routes are rate limited (5 per minute per IP + username/email).
Every test below therefore uses its OWN username/email, so tests never block each other.
"""

import io
import re
import sqlite3

import pytest
from werkzeug.security import generate_password_hash

from test_crud import (
    app,
    doc_a,
    CSRF,
    VALID,
    PNG,
    anon_client,
    rows,  # noqa: F401  (fixtures/helpers)
    create_patient,
    edit,
)
import app as ehr

PW = "Strong-Pass-2026!"


def text(r):
    return r.get_data(as_text=True)


def under(html, field_id, message):
    """True if `message` is printed directly after the field with id=field_id
    (i.e. before the next input, textarea, select or label starts)."""
    m = re.search(r'id="%s"[^>]*>' % re.escape(field_id), html)
    assert m, f"no field with id={field_id!r} on the page"
    nxt = re.search(r"<(input|textarea|select|label)\b", html[m.end() :])
    stop = m.end() + (nxt.start() if nxt else len(html))
    return message in html[m.end() : stop]


def no_top_banner(html):
    return "alert-danger" not in html and "alert-warning" not in html


# =================================================================== register
def register(app, **changes):
    data = {
        "_csrf": CSRF,
        "full_name": "Dr Test",
        "username": "inline_reg",
        "email": "inline_reg@test.de",
        "password": PW,
        "password2": PW,
        **changes,
    }
    return anon_client(app).post("/register", data=data)


@pytest.mark.parametrize(
    "changes,field,message",
    [
        pytest.param(
            {"full_name": ""}, "full_name", "Full name is required.", id="no-name"
        ),
        pytest.param(
            {"username": "a b"},
            "username",
            "Username: 3-30 letters, digits, . _ -",
            id="bad-username",
        ),
        pytest.param(
            {"email": "name.surname1gmail.com"},
            "email",
            "Enter a valid email address",
            id="bad-email",
        ),
        pytest.param(
            {"password": "short", "password2": "short"},
            "password",
            "Password needs",
            id="weak-password",
        ),
        pytest.param(
            {"password2": "Different-Pass-1!"},
            "password2",
            "Passwords do not match.",
            id="mismatch",
        ),
    ],
)
def test_register_error_is_under_its_field(app, changes, field, message):
    r = register(app, **changes)
    html = text(r)
    assert r.status_code == 200
    assert under(html, field, message)
    assert no_top_banner(html)
    assert len(rows(app, "SELECT id FROM doctors")) == 0


def test_register_taken_username_is_under_the_username_box(app):
    register(app)  # first registration works
    r = register(app, email="other@test.de")  # same username again
    assert under(text(r), "username", "Username is already registered.")
    assert no_top_banner(text(r))


def test_register_keeps_input_but_never_passwords(app):
    html = text(register(app, email="broken"))
    assert 'value="inline_reg"' in html  # username is kept
    assert PW not in html  # passwords are never sent back


# =================================================================== login
def test_login_wrong_password_is_under_the_password_box(app):
    r = anon_client(app).post(
        "/login",
        data={"_csrf": CSRF, "username": "inline_login_1", "password": "wrong"},
    )
    html = text(r)
    assert under(html, "password-l", "Wrong username or password.")
    assert 'value="inline_login_1"' in html  # username stays filled in
    assert no_top_banner(html)


def test_login_unconfirmed_account_message_is_under_the_username_box(app):
    con = sqlite3.connect(app.config["DATABASE"])
    con.execute(
        "INSERT INTO doctors(username,email,full_name,password_hash,confirmed,created_at) "
        "VALUES('inline_login_2','inline_login_2@test.de','Dr New',?,0,'2026-01-01')",
        (generate_password_hash(PW),),
    )
    con.commit()
    con.close()
    r = anon_client(app).post(
        "/login", data={"_csrf": CSRF, "username": "inline_login_2", "password": PW}
    )
    html = text(r)
    assert under(html, "username", "Please confirm your email address first")
    assert no_top_banner(html)


def test_login_rate_limit_message_is_inside_the_form_above_the_button(app):
    c = anon_client(app)
    for _ in range(5):
        c.post(
            "/login",
            data={"_csrf": CSRF, "username": "inline_login_3", "password": "wrong"},
        )
    r = c.post(
        "/login",
        data={"_csrf": CSRF, "username": "inline_login_3", "password": "wrong"},
    )
    html = text(r)
    assert r.status_code == 429
    assert "Too many attempts" in html
    assert html.index("Too many attempts") < html.index(
        "Sign in</button>"
    )  # right above the button
    assert no_top_banner(html)


# =================================================================== forgot password
def test_forgot_rate_limit_message_is_under_the_email_box(app):
    c = anon_client(app)
    for _ in range(5):
        c.post("/forgot", data={"_csrf": CSRF, "email": "inline_forgot@test.de"})
    r = c.post("/forgot", data={"_csrf": CSRF, "email": "inline_forgot@test.de"})
    assert r.status_code == 429
    assert under(text(r), "email", "Too many attempts")
    assert no_top_banner(text(r))


# =================================================================== reset password
def test_reset_errors_are_under_the_two_password_boxes(app):
    con = sqlite3.connect(app.config["DATABASE"])
    cur = con.execute(
        "INSERT INTO doctors(username,email,full_name,password_hash,confirmed,created_at) "
        "VALUES('inline_reset','inline_reset@test.de','Dr R',?,1,'2026-01-01')",
        (generate_password_hash(PW),),
    )
    con.commit()
    doctor_id = cur.lastrowid
    con.close()
    with ehr.app.app_context():
        token = ehr.make_token(doctor_id, "reset", 1)
    r = anon_client(app).post(
        f"/reset/{token}",
        data={"_csrf": CSRF, "password": "short", "password2": "other"},
    )
    html = text(r)
    assert under(
        html, "password", "Password needs"
    )  # both problems at once, each under its box
    assert under(html, "password2", "Passwords do not match.")
    assert no_top_banner(html)


# =================================================================== usability survey
def test_survey_marks_each_unanswered_question_and_keeps_the_answers(app):
    answers = {f"q{i}": "3" for i in range(1, 11)}
    del answers["q4"], answers["q9"]
    r = anon_client(app).post(
        "/sus", data={"_csrf": CSRF, "participant": "AB", "comment": "fine", **answers}
    )
    html = text(r)
    assert (
        html.count("Please choose a rating from 1 to 5.") == 2
    )  # exactly the two open questions
    # the first message sits under question 4 (after its last radio button, before question 5 starts)
    assert (
        html.index('for="q4_5"')
        < html.index("Please choose a rating from 1 to 5.")
        < html.index(ehr.SUS_ITEMS[4])
    )
    assert 'value="AB"' in html and "fine</textarea>" in html  # other input is kept
    assert (
        len(re.findall(r"\bchecked\b", html)) == 8
    )  # the 8 given answers stay selected
    assert no_top_banner(html)
    assert len(rows(app, "SELECT id FROM sus_responses")) == 0


# =================================================================== patient form
@pytest.mark.parametrize(
    "changes,field,message",
    [
        pytest.param(
            {"first_name": ""}, "first_name", "First name is required.", id="first-name"
        ),
        pytest.param(
            {"last_name": ""}, "last_name", "Last name is required.", id="last-name"
        ),
        pytest.param(
            {"first_name": "A" * 101},
            "first_name",
            "First Name is too long",
            id="first-name-long",
        ),
        pytest.param(
            {"dob": "2900-01-01"},
            "dob",
            "Date of birth cannot be in the future.",
            id="future-dob",
        ),
        pytest.param({"dob": ""}, "dob", "Date of birth is required", id="no-dob"),
        pytest.param(
            {"phone": "call me"},
            "phone",
            "Phone number contains invalid characters.",
            id="phone",
        ),
        pytest.param(
            {"weight_kg": "900"},
            "weight_kg",
            "Weight (kg): 900 is not valid.",
            id="weight",
        ),
        pytest.param(
            {"height_cm": "abc"},
            "height_cm",
            "Height (cm): abc is not valid.",
            id="height",
        ),
        pytest.param(
            {"heart_rate": "72.5"},
            "heart_rate",
            "Heart rate (bpm): 72.5 is not valid.",
            id="pulse",
        ),
        pytest.param(
            {"bp_sys": "999"}, "bp_sys", "Systolic BP: 999 is not valid.", id="bp-range"
        ),
        pytest.param(
            {"bp_sys": "100", "bp_dia": "120"},
            "bp_sys",
            "Systolic BP must be higher",
            id="bp-order",
        ),
        pytest.param(
            {"bp_sys": "", "bp_dia": "80"},
            "bp_sys",
            "Both blood pressure values must be provided.",
            id="bp-sys-missing",
        ),
        pytest.param(
            {"bp_sys": "120", "bp_dia": ""},
            "bp_dia",
            "Both blood pressure values must be provided.",
            id="bp-dia-missing",
        ),
    ],
)
def test_patient_error_is_under_its_field(app, doc_a, changes, field, message):
    r = create_patient(doc_a, **changes)
    html = text(r)
    assert r.status_code == 200
    assert under(html, field, message)
    assert no_top_banner(html)
    assert len(rows(app, "SELECT id FROM patients")) == 0


def test_patient_gender_error_is_under_the_radio_buttons(app, doc_a):
    html = text(create_patient(doc_a, gender="Robot"))
    assert (
        html.index('for="g3"')
        < html.index("Please choose a gender.")
        < html.index('id="phone"')
    )
    assert no_top_banner(html)


def test_patient_invalid_billing_status_is_under_the_status_box(app, doc_a):
    html = text(create_patient(doc_a, billing_status="free"))
    assert html.index('id="billing_status"') < html.index("Invalid billing status.")
    assert no_top_banner(html)


def test_patient_each_bad_field_gets_its_own_message(app, doc_a):
    html = text(create_patient(doc_a, first_name="", heart_rate="999", phone="x"))
    assert html.count("invalid-feedback d-block") == 3
    assert under(html, "first_name", "First name is required.")
    assert under(html, "heart_rate", "Heart rate (bpm): 999 is not valid.")
    assert under(html, "phone", "Phone number contains invalid characters.")


# ---- bug found while doing this: a rejected image type crashed with HTTP 500 (KeyError: 'image_file')
def test_create_with_wrong_image_type_shows_message_under_the_image_box(app, doc_a):
    r = create_patient(doc_a, image=(io.BytesIO(b"x"), "evil.php"))
    assert r.status_code == 200  # was: 500
    assert under(text(r), "image", "Image must be PNG, JPG, GIF or WEBP.")
    assert len(rows(app, "SELECT id FROM patients")) == 0


def test_edit_with_wrong_image_type_keeps_the_old_image(app, doc_a):
    create_patient(doc_a, image=(io.BytesIO(PNG), "old.png"))
    pid, old = [
        (p["id"], p["image_file"])
        for p in rows(app, "SELECT id, image_file FROM patients")
    ][0]
    r = edit(doc_a, pid, image=(io.BytesIO(b"x"), "evil.php"))
    assert r.status_code == 200  # was: 500
    assert under(text(r), "image", "Image must be PNG, JPG, GIF or WEBP.")
    assert (
        rows(app, "SELECT image_file FROM patients WHERE id=?", (pid,))[0]["image_file"]
        == old
    )


# =================================================================== pages without an error show none
@pytest.mark.parametrize("path", ["/login", "/register", "/forgot", "/sus"])
def test_fresh_public_pages_show_no_error_markup(app, path):
    ehr.limiter.reset()  # /login and /forgot also count plain page views; start from zero
    html = text(anon_client(app).get(path))
    assert "is-invalid" not in html and "d-block" not in html


def test_fresh_patient_form_shows_no_error_markup(app, doc_a):
    html = text(doc_a.get("/patients/new"))
    assert "is-invalid" not in html and "invalid-feedback d-block" not in html

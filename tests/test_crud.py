"""
CRUD tests for patient records.
Run from the project folder:   python -m pytest tests/test_crud.py -v

Best practices used here:
- Every test gets its OWN fresh temporary database and upload folder (isolation),
  so the real ehr.db is never touched and tests don't depend on each other.
- Arrange / Act / Assert structure in each test.
- We check the HTTP response AND the database row (did it really change?).
- Happy path + invalid input + "other doctor" (authorization) cases.
"""

import io
import os
import sqlite3
import sys
import tempfile
import time
import pytest

# Point the app at a throw-away database BEFORE importing it
_tmp = tempfile.mkdtemp()
os.environ["EHR_DB"] = os.path.join(_tmp, "import.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as ehr  # noqa: E402

from werkzeug.security import generate_password_hash  # noqa: E402

CSRF = "test-csrf-token"
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
)
VALID = {
    "first_name": "Eva",
    "last_name": "Test",
    "dob": "1990-05-05",
    "gender": "Female",
    "weight_kg": "60",
    "height_cm": "170",
    "bp_sys": "120",
    "bp_dia": "80",
    "allergies": ["Latex", "Nuts"],
    "immunizations": ["Tetanus"],
    "medical_history": "Asthma since childhood",
}


# ------------------------------------------------------------------ fixtures
@pytest.fixture
def app(tmp_path):
    """Fresh database + upload folder for every single test."""
    ehr.app.config.update(
        TESTING=True,
        DATABASE=str(tmp_path / "test.db"),
        UPLOAD_DIR=str(tmp_path / "uploads"),
        SMTP_HOST="",
    )  # demo mode: tests never send real email
    os.makedirs(ehr.app.config["UPLOAD_DIR"])
    ehr.init_db()
    yield ehr.app


def make_doctor(app, username):
    con = sqlite3.connect(app.config["DATABASE"])
    cur = con.execute(
        "INSERT INTO doctors(username,email,full_name,password_hash,confirmed,created_at) "
        "VALUES(?,?,?,?,1,'2026-01-01')",
        (
            username,
            f"{username}@test.de",
            f"Dr {username}",
            generate_password_hash("x"),
        ),
    )
    con.commit()
    con.close()
    return cur.lastrowid


def logged_in_client(app, doctor_id):
    c = app.test_client()
    with c.session_transaction() as s:
        s["doctor_id"] = doctor_id
        s["_csrf"] = CSRF
        s["login_at"] = s["last_seen"] = (
            time.time()
        )  # a fresh session (see the session time limits)
    return c


def anon_client(app):
    """A browser that is NOT logged in, but has a CSRF token (needed for every form)."""
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = CSRF
    return c


@pytest.fixture
def doc_a(app):
    return logged_in_client(app, make_doctor(app, "dra"))


@pytest.fixture
def doc_b(app):
    return logged_in_client(app, make_doctor(app, "drb"))


def rows(app, sql, args=()):
    con = sqlite3.connect(app.config["DATABASE"])
    con.row_factory = sqlite3.Row
    r = con.execute(sql, args).fetchall()
    con.close()
    return r


def create_patient(client, **changes):
    data = {**VALID, **changes, "_csrf": CSRF}
    return client.post("/patients/new", data=data, content_type="multipart/form-data")


# ------------------------------------------------------------------ CREATE
def test_create_saves_all_fields(app, doc_a):
    r = create_patient(doc_a, image=(io.BytesIO(PNG), "scan.png"))
    assert r.status_code == 302  # redirect = success
    p = rows(app, "SELECT * FROM patients")[0]
    assert (p["first_name"], p["last_name"], p["gender"]) == ("Eva", "Test", "Female")
    assert p["allergies"] == "Latex,Nuts"  # checkboxes stored
    assert p["weight_kg"] == 60.0
    assert os.path.exists(os.path.join(app.config["UPLOAD_DIR"], p["image_file"]))


@pytest.mark.parametrize(
    "field,value",
    [
        ("first_name", ""),  # required
        ("dob", "2900-01-01"),  # future date
        ("dob", "05.05.1990"),  # wrong format (German style)   ← new
        ("dob", ""),  # missing                       ← new
        ("gender", "Robot"),  # not a radio option
        ("bp_sys", "999"),  # out of range
        ("weight_kg", "abc"),  # not a number
    ],
)
def test_create_rejects_invalid_input(app, doc_a, field, value):
    create_patient(doc_a, **{field: value})
    assert rows(app, "SELECT * FROM patients") == []  # nothing saved


def test_create_ignores_unknown_checkbox_values(app, doc_a):
    create_patient(doc_a, allergies=["Latex", "<script>"])
    assert rows(app, "SELECT allergies FROM patients")[0]["allergies"] == "Latex"


def test_create_without_csrf_is_blocked(app, doc_a):
    r = doc_a.post("/patients/new", data=VALID)
    assert r.status_code == 400
    assert rows(app, "SELECT * FROM patients") == []


def test_create_requires_login(app):
    r = app.test_client().get("/patients/new")
    assert r.status_code == 302 and "/login" in r.location


def test_create_image_too_large_rejected(app, doc_a):
    big = b"x" * (6 * 1024 * 1024)  # 6 MB
    r = create_patient(doc_a, image=(io.BytesIO(big), "big.png"))
    assert r.status_code == 413  # "Payload Too Large"
    assert rows(app, "SELECT * FROM patients") == []  # nothing saved


def test_create_invalid_with_image_leaves_no_file(app, doc_a):
    create_patient(doc_a, bp_sys="999", image=(io.BytesIO(PNG), "x.png"))
    assert rows(app, "SELECT * FROM patients") == []
    assert os.listdir(app.config["UPLOAD_DIR"]) == []


# ------------------------------------------------------------------ READ
def test_list_and_view_own_patient(app, doc_a):
    create_patient(doc_a)
    pid = rows(app, "SELECT id FROM patients")[0]["id"]
    assert "Test, Eva" in doc_a.get("/patients").get_data(as_text=True)
    assert doc_a.get(f"/patients/{pid}").status_code == 200


def test_search(app, doc_a):
    create_patient(doc_a)
    create_patient(doc_a, first_name="Max", last_name="Muster")
    html = doc_a.get("/patients?q=Must").get_data(as_text=True)
    assert "Muster" in html and "Test, Eva" not in html


def test_other_doctor_cannot_read(app, doc_a, doc_b):
    create_patient(doc_a, image=(io.BytesIO(PNG), "scan.png"))
    pid = rows(app, "SELECT id FROM patients")[0]["id"]
    assert doc_b.get(f"/patients/{pid}").status_code == 404
    assert doc_b.get(f"/patients/{pid}/image").status_code == 404
    assert "Eva" not in doc_b.get("/patients").get_data(as_text=True)


# ------------------------------------------------------------------ UPDATE
def test_update_changes_row(app, doc_a):
    create_patient(doc_a)
    pid = rows(app, "SELECT id FROM patients")[0]["id"]
    r = doc_a.post(
        f"/patients/{pid}/edit",
        data={**VALID, "_csrf": CSRF, "last_name": "Neu"},
        content_type="multipart/form-data",
    )
    assert r.status_code == 302
    assert (
        rows(app, "SELECT last_name FROM patients WHERE id=?", (pid,))[0]["last_name"]
        == "Neu"
    )


def test_other_doctor_cannot_update(app, doc_a, doc_b):
    create_patient(doc_a)
    pid = rows(app, "SELECT id FROM patients")[0]["id"]
    r = doc_b.post(
        f"/patients/{pid}/edit",
        data={**VALID, "_csrf": CSRF, "last_name": "Hacked"},
        content_type="multipart/form-data",
    )
    assert r.status_code == 404
    assert rows(app, "SELECT last_name FROM patients")[0]["last_name"] == "Test"


# ------------------------------------------------------------------ IMAGE BUG (fixed)
# Bug: the old image was deleted BEFORE the form was validated.
# Rule after the fix: validate -> save to database -> only then delete old files.
# Each test checks BOTH storage places: the name in the database AND the file on disk.


def image_files(app):
    """Set of all file names in the uploads folder."""
    return set(os.listdir(app.config["UPLOAD_DIR"]))


def image_of(app, pid):
    return rows(app, "SELECT image_file FROM patients WHERE id=?", (pid,))[0][
        "image_file"
    ]


def edit(client, pid, **changes):
    # A real browser always sends the file field, empty if no file was chosen.
    changes.setdefault("image", (io.BytesIO(b""), ""))
    data = {**VALID, **changes, "_csrf": CSRF}
    return client.post(
        f"/patients/{pid}/edit", data=data, content_type="multipart/form-data"
    )


@pytest.fixture
def patient_with_image(app, doc_a):
    """Arrange step shared by all image tests: one patient that has one image."""
    create_patient(doc_a, image=(io.BytesIO(PNG), "old.png"))
    p = rows(app, "SELECT id, image_file FROM patients")[0]
    assert image_files(app) == {p["image_file"]}  # sanity check: exactly 1 file
    return p["id"], p["image_file"]


# test_edit_without_image_field_does_not_crash
def test_edit_without_image_field_does_not_crash(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    r = doc_a.post(
        f"/patients/{pid}/edit", data={**VALID, "_csrf": CSRF, "remove_image": "1"}
    )
    assert r.status_code == 302  # saved, no 500 error
    assert image_of(app, pid) is None  # the image was removed as requested


# Situation A: new image + invalid form
def test_A_failed_edit_keeps_old_image(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    r = edit(doc_a, pid, bp_sys="999", image=(io.BytesIO(PNG), "new.png"))
    assert r.status_code == 200  # form shown again, not saved
    assert image_of(app, pid) == old_img  # database unchanged
    assert old_img in image_files(app)  # old file still on disk


def test_A_failed_edit_leaves_no_orphan_file(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    edit(doc_a, pid, bp_sys="999", image=(io.BytesIO(PNG), "new.png"))
    assert image_files(app) == {old_img}  # the new upload was cleaned up


# Situation B: new image + valid form
def test_B_replace_image_deletes_old_file(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    r = edit(doc_a, pid, image=(io.BytesIO(PNG), "new.png"))
    assert r.status_code == 302  # saved
    new_img = image_of(app, pid)
    assert new_img != old_img  # database points to the new image
    assert image_files(app) == {new_img}  # old file gone, new file there
    assert doc_a.get(f"/patients/{pid}/image").status_code == 200


# Situation C1: "Remove image" + invalid form
def test_C1_remove_image_with_error_keeps_image(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    r = edit(doc_a, pid, bp_sys="999", remove_image="1")
    assert r.status_code == 200
    assert image_of(app, pid) == old_img
    assert image_files(app) == {old_img}


# Situation C2: "Remove image" + valid form
def test_C2_remove_image_deletes_file(app, doc_a, patient_with_image):
    pid, _ = patient_with_image
    r = edit(doc_a, pid, remove_image="1")
    assert r.status_code == 302
    assert image_of(app, pid) is None  # database: no image
    assert image_files(app) == set()  # file deleted
    assert doc_a.get(f"/patients/{pid}/image").status_code == 404


# Edit without touching the image must not change it
def test_edit_without_new_image_keeps_image(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    r = edit(doc_a, pid, last_name="Neu")
    assert r.status_code == 302
    assert image_of(app, pid) == old_img
    assert image_files(app) == {old_img}


def test_replace_image_when_old_file_missing(app, doc_a):
    create_patient(doc_a, image=(io.BytesIO(PNG), "old.png"))
    p = rows(app, "SELECT id, image_file FROM patients")[0]
    os.remove(os.path.join(app.config["UPLOAD_DIR"], p["image_file"]))
    r = edit(doc_a, p["id"], image=(io.BytesIO(PNG), "new.png"))
    assert r.status_code == 302
    new_img = image_of(app, p["id"])
    assert new_img != p["image_file"]
    assert image_files(app) == {new_img}


# ------------------------------------------------------------------ DELETE
def test_delete_removes_row_and_image(app, doc_a):
    create_patient(doc_a, image=(io.BytesIO(PNG), "scan.png"))
    p = rows(app, "SELECT id, image_file FROM patients")[0]
    r = doc_a.post(f"/patients/{p['id']}/delete", data={"_csrf": CSRF})
    assert r.status_code == 302
    assert rows(app, "SELECT * FROM patients") == []
    assert not os.path.exists(os.path.join(app.config["UPLOAD_DIR"], p["image_file"]))


def test_delete_patient_when_image_file_missing(app, doc_a):
    create_patient(doc_a, image=(io.BytesIO(PNG), "scan.png"))
    p = rows(app, "SELECT id, image_file FROM patients")[0]
    os.remove(os.path.join(app.config["UPLOAD_DIR"], p["image_file"]))
    r = doc_a.post(f"/patients/{p['id']}/delete", data={"_csrf": CSRF})
    assert r.status_code == 302
    assert rows(app, "SELECT * FROM patients") == []


def test_delete_needs_post(app, doc_a):
    create_patient(doc_a)
    pid = rows(app, "SELECT id FROM patients")[0]["id"]
    assert doc_a.get(f"/patients/{pid}/delete").status_code == 405
    assert len(rows(app, "SELECT * FROM patients")) == 1


def test_other_doctor_cannot_delete(app, doc_a, doc_b):
    create_patient(doc_a)
    pid = rows(app, "SELECT id FROM patients")[0]["id"]
    assert (
        doc_b.post(f"/patients/{pid}/delete", data={"_csrf": CSRF}).status_code == 404
    )
    assert len(rows(app, "SELECT * FROM patients")) == 1


# ------------------------------------------------------------------ UNIT TESTS
def test_age_invalid_date_returns_none():
    assert ehr.age("not a date") is None
    assert ehr.age("2000-01-01") == 26


# ------------------------------------------------------------------row image delete
def test_failed_delete_keeps_image(app, doc_a):
    create_patient(doc_a, image=(io.BytesIO(PNG), "scan.png"))
    p = rows(app, "SELECT id, image_file FROM patients")[0]
    con = sqlite3.connect(app.config["DATABASE"])
    con.execute(
        "CREATE TRIGGER block_delete BEFORE DELETE ON patients "
        "BEGIN SELECT RAISE(ABORT, 'simulated database error'); END"
    )
    con.commit()
    con.close()
    with pytest.raises(sqlite3.IntegrityError):
        doc_a.post(f"/patients/{p['id']}/delete", data={"_csrf": CSRF})
    assert len(rows(app, "SELECT * FROM patients")) == 1
    assert os.path.exists(os.path.join(app.config["UPLOAD_DIR"], p["image_file"]))


# ------------------------------------------------------------------ wrong image type
def test_create_with_wrong_image_type_shows_error(app, doc_a):
    r = create_patient(doc_a, image=(io.BytesIO(b"just text"), "notes.txt"))
    assert r.status_code == 200
    assert "Image must be PNG, JPG, GIF or WEBP." in r.get_data(as_text=True)
    assert rows(app, "SELECT * FROM patients") == []


def test_edit_with_wrong_image_type_keeps_old_image(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    r = edit(doc_a, pid, image=(io.BytesIO(b"just text"), "notes.txt"))
    assert r.status_code == 200
    assert "Image must be PNG, JPG, GIF or WEBP." in r.get_data(as_text=True)
    assert image_of(app, pid) == old_img


# ------------------------------------------------------------------ IMAGE CONTENT
# The file ending is chosen by whoever uploads the file, so it proves nothing. The first
# bytes of a file ("magic number") show what it really is.
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 20
GIF = b"GIF89a" + b"\x00" * 20
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 20
FAKE = b"<html><script>alert('not an image')</script></html>"


def test_create_with_fake_png_shows_error(app, doc_a):
    r = create_patient(doc_a, image=(io.BytesIO(FAKE), "photo.png"))
    assert r.status_code == 200
    assert "not a valid PNG, JPG, GIF or WEBP image" in r.get_data(as_text=True)
    assert rows(app, "SELECT * FROM patients") == []  # nothing saved
    assert os.listdir(app.config["UPLOAD_DIR"]) == []  # no file stored


def test_edit_with_fake_png_keeps_old_image(app, doc_a, patient_with_image):
    pid, old_img = patient_with_image
    r = edit(doc_a, pid, image=(io.BytesIO(FAKE), "new.png"))
    assert "not a valid PNG, JPG, GIF or WEBP image" in r.get_data(as_text=True)
    assert image_of(app, pid) == old_img
    assert os.listdir(app.config["UPLOAD_DIR"]) == [old_img]  # fake not stored


@pytest.mark.parametrize(
    "content, name, saved_as",
    [
        (PNG, "scan.png", ".png"),
        (JPG, "scan.jpg", ".jpg"),
        (GIF, "scan.gif", ".gif"),
        (WEBP, "scan.webp", ".webp"),
        (JPG, "scan.png", ".jpg"),  # real JPEG with the wrong ending
    ],
    ids=["png", "jpg", "gif", "webp", "jpg-named-png"],
)
def test_real_image_is_saved_with_ending_of_its_content(
    app, doc_a, content, name, saved_as
):
    create_patient(doc_a, image=(io.BytesIO(content), name))
    p = rows(app, "SELECT image_file FROM patients")[0]
    assert p["image_file"].endswith(saved_as)

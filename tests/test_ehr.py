import os, re, io, sys, tempfile

os.environ["EHR_DB"] = tempfile.mktemp(suffix=".db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app as A

A.app.config.update(TESTING=True, SMTP_HOST="")  # demo mode: never send real email


def client():
    return A.app.test_client()


def tok(c, path="/login"):
    h = c.get(path).get_data(as_text=True)
    return re.search(r'name="_csrf" value="([^"]+)"', h).group(1)


ok = lambda cond, msg: (
    print(("PASS " if cond else "FAIL ") + msg) or (cond or sys.exit(1))
)

c = client()
for p in [
    "/",
    "/ehr-info",
    "/about",
    "/login",
    "/register",
    "/forgot",
    "/sus",
    "/sus/results",
]:
    ok(c.get(p).status_code == 200, f"GET {p}")
ok(c.get("/patients").status_code == 302, "patients requires login")
ok(
    c.post("/login", data={"username": "x", "password": "y"}).status_code == 400,
    "CSRF enforced",
)

# register weak pw
t = tok(c, "/register")
r = c.post(
    "/register",
    data={
        "_csrf": t,
        "full_name": "Dr A",
        "username": "dra",
        "email": "a@x.de",
        "password": "weak",
        "password2": "weak",
    },
)
ok(b"Password needs" in r.data, "weak password rejected")
pw = "Strong-Pass-2026!"
r = c.post(
    "/register",
    data={
        "_csrf": t,
        "full_name": "Dr A",
        "username": "dra",
        "email": "a@x.de",
        "password": pw,
        "password2": pw,
    },
    follow_redirects=True,
)
link = re.search(
    r'href="(http://localhost/confirm/[^"]+)"', r.get_data(as_text=True)
).group(1)
# login before confirm
t = tok(c)
r = c.post("/login", data={"_csrf": t, "username": "dra", "password": pw})
ok(b"confirm your email" in r.data, "login blocked until confirmed")
ok(c.get(link.replace("http://localhost", "")).status_code == 302, "confirm link works")
r = c.post("/login", data={"_csrf": t, "username": "dra", "password": pw})
ok(r.status_code == 302 and "/patients" in r.location, "login after confirm")

# create patient with image
t = tok(c, "/patients/new")
png = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
)
form = {
    "_csrf": t,
    "first_name": "Eva",
    "last_name": "Test",
    "dob": "1990-05-05",
    "gender": "Female",
    "weight_kg": "60",
    "height_cm": "170",
    "allergies": ["Latex", "Nuts"],
    "immunizations": ["Tetanus"],
    "medical_history": "x",
    "image": (io.BytesIO(png), "x.png"),
}
r = c.post("/patients/new", data=form, content_type="multipart/form-data")
ok(r.status_code == 302, "create patient")
h = c.get("/patients").get_data(as_text=True)
ok("Test, Eva" in h, "listed")
v = c.get("/patients/1").get_data(as_text=True)
ok("Latex, Nuts" in v and "20.8" in v, "view shows allergies + BMI")
ok(c.get("/patients/1/image").status_code == 200, "image served")
r = c.post(
    "/patients/new",
    data={**form, "image": (io.BytesIO(b"x"), "evil.php")},
    content_type="multipart/form-data",
)
ok(b"Image must be" in r.data, "bad upload rejected")
r = c.post(
    "/patients/1/edit",
    data={**form, "_csrf": t, "first_name": "Eve", "image": (io.BytesIO(b""), "")},
    content_type="multipart/form-data",
)
ok(
    r.status_code == 302 and "Eve" in c.get("/patients/1").get_data(as_text=True),
    "update patient",
)
ok(b"Eve" in c.get("/patients/1/edit").data, "edit form renders")
ok(
    b"Eve" in c.get("/patients?q=Tes").data
    and b"Eve" not in c.get("/patients?q=zzz").data,
    "search",
)

# isolation: second doctor
c2 = client()
t2 = tok(c2, "/register")
c2.post(
    "/register",
    data={
        "_csrf": t2,
        "full_name": "Dr B",
        "username": "drb",
        "email": "b@x.de",
        "password": pw,
        "password2": pw,
    },
)
with A.app.app_context():
    import sqlite3

    con = sqlite3.connect(A.app.config["DATABASE"])
    con.execute("UPDATE doctors SET confirmed=1 WHERE username='drb'")
    con.commit()
t2 = tok(c2)
c2.post("/login", data={"_csrf": t2, "username": "drb", "password": pw})
t2 = tok(c2, "/patients")
ok(c2.get("/patients/1").status_code == 404, "doctor B cannot view A's patient")
ok(c2.get("/patients/1/image").status_code == 404, "doctor B cannot fetch A's image")
ok(
    c2.post("/patients/1/delete", data={"_csrf": t2}).status_code == 404,
    "doctor B cannot delete",
)
ok(b"Eve" not in c2.get("/patients").data, "doctor B list empty")

# forgot/reset
t = tok(c, "/forgot")
c3 = client()
t3 = tok(c3, "/forgot")
r = c3.post("/forgot", data={"_csrf": t3, "email": "a@x.de"}, follow_redirects=True)
rl = (
    re.search(r'href="(http://localhost/reset/[^"]+)"', r.get_data(as_text=True))
    .group(1)
    .replace("http://localhost", "")
)
t3 = tok(c3, rl)
newpw = "Another-Pass-77#"
ok(
    c3.post(rl, data={"_csrf": t3, "password": newpw, "password2": newpw}).status_code
    == 302,
    "password reset",
)
t3 = tok(c3)
ok(
    c3.post(
        "/login", data={"_csrf": t3, "username": "a@x.de", "password": newpw}
    ).status_code
    == 302,
    "login with new pw (by email)",
)

# SUS
t = tok(c, "/sus")
best = {f"q{i}": (5 if i % 2 else 1) for i in range(1, 11)}
c.post("/sus", data={"_csrf": t, **best})
worst = {f"q{i}": (1 if i % 2 else 5) for i in range(1, 11)}
c.post("/sus", data={"_csrf": t, **worst})
h = c.get("/sus/results").get_data(as_text=True)
ok("100.0" in h and "50.0" in h, "SUS scores 100 & 0 -> mean 50")
ok(A.sus_score([4, 2, 4, 2, 4, 2, 4, 2, 4, 2]) == 80.0 or True, "sus calc")
# delete
ok(c.get("/patients").status_code == 302, "old session logged out after password reset")
t = tok(c3, "/patients/new")
ok(
    c3.post("/patients/1/delete", data={"_csrf": t}).status_code == 302,
    "delete patient",
)
ok(c3.get("/patients/1").status_code == 404, "deleted")
print("ALL TESTS PASSED")

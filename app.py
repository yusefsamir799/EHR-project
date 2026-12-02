"""
EHR Application of Health Informatics  (THD, Prof. Dr. Mouzhi Ge)
Backend: Python + Flask + SQLite.  Frontend: HTML5, CSS3, Bootstrap 5, flatpickr.
"""

import os, re, secrets, smtplib, sqlite3, uuid, threading, math, time
from datetime import datetime, timedelta
from email.message import EmailMessage
from functools import wraps

from markupsafe import Markup
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

BASE = os.path.abspath(os.path.dirname(__file__))
app = Flask(__name__)


def secret_key_from(environ):
    """Return the key that signs the session cookie.

    SECRET_KEY from the environment if set (a real server); otherwise a new random key at every start.
    A key written in the code would be public, so anyone could sign their own session cookie.
    Trade-off: without the variable, restarting the app signs everyone out.
    """
    return environ.get("SECRET_KEY") or secrets.token_hex(32)


app.config.update(
    SECRET_KEY=secret_key_from(os.environ),
    DATABASE=os.environ.get("EHR_DB", os.path.join(BASE, "ehr.db")),
    UPLOAD_DIR=os.path.join(BASE, "uploads"),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,  # 5 MB upload limit
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SMTP_HOST=os.environ.get("SMTP_HOST", ""),
    SMTP_PORT=int(os.environ.get("SMTP_PORT", "587")),
    SMTP_USER=os.environ.get("SMTP_USER", ""),
    SMTP_PASS=os.environ.get("SMTP_PASS", ""),
    MAIL_FROM=os.environ.get("MAIL_FROM", "ehr@localhost"),
)
os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
ALLOWED_IMG = {"png", "jpg", "jpeg", "gif", "webp"}

DUMMY_HASH = generate_password_hash("dummy")


# ------------------------------------------------------------- RATE LIMITING
def limit_key():
    # Login finds the account without looking at upper/lower case, so "Victim" and "victim" are one
    # account and must share one counter. Without lower(), each spelling got its own 5 tries.
    user = (
        request.form.get("username") or request.form.get("email") or ""
    ).strip().lower() or "anon"
    return f"{get_remote_address()}-{user}"


limiter = Limiter(get_remote_address, app=app, storage_uri="memory://")


@app.errorhandler(429)
def ratelimit_handler(e):
    msg = "Too many attempts. Please try again later."
    if request.path == "/forgot":
        return render_template(
            "forgot.html", errs={"email": msg}
        ), 429  # under the email box
    return render_template(
        "login.html", errs={"_form": msg}
    ), 429  # above the Sign in button


SCHEMA = """
CREATE TABLE IF NOT EXISTS doctors(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  email TEXT UNIQUE NOT NULL,
  full_name TEXT NOT NULL,
  specialty TEXT,
  password_hash TEXT NOT NULL,
  confirmed INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  session_version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tokens(
  token TEXT PRIMARY KEY,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
  purpose TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS patients(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
  first_name TEXT NOT NULL, last_name TEXT NOT NULL,
  dob TEXT NOT NULL, gender TEXT NOT NULL,
  phone TEXT, insurance_no TEXT,
  medical_history TEXT, medications TEXT,
  allergies TEXT,
  immunizations TEXT,
  lab_results TEXT,
  weight_kg REAL, height_cm REAL, bp_sys INTEGER, bp_dia INTEGER, heart_rate INTEGER,
  billing_info TEXT, billing_status TEXT DEFAULT 'open',
  image_file TEXT, image_caption TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sus_responses(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  participant TEXT, q1 INT,q2 INT,q3 INT,q4 INT,q5 INT,q6 INT,q7 INT,q8 INT,q9 INT,q10 INT,
  score REAL NOT NULL, comment TEXT, created_at TEXT NOT NULL
);
"""


def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d is not None:
        d.close()


def init_db():
    con = sqlite3.connect(app.config["DATABASE"])
    con.executescript(SCHEMA)
    try:
        con.execute(
            "ALTER TABLE doctors ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0"
        )
    except sqlite3.OperationalError:
        pass  # Column already exists
    con.commit()
    con.close()


# ------------------------------------------------------------------ helpers
def now():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def csrf_protect():
    if request.method == "POST":
        expected = session.get("_csrf")
        sent = request.form.get("_csrf", "")
        # No token in the session = this browser never loaded a form from us: reject. (A fallback
        # value here would be a password everyone knows.) Compare as bytes: compare_digest raises
        # TypeError for text with non-ASCII characters, which would show the visitor HTTP 500.
        if not expected or not secrets.compare_digest(sent.encode(), expected.encode()):
            abort(400, "Invalid or missing CSRF token.")


def epoch():
    """Current time in seconds. A function of its own, so tests can move the clock."""
    return time.time()


# Session time limits (NIST SP 800-63B, OWASP Session Management Cheat Sheet):
# signed out after 30 minutes without activity, and 12 hours after signing in even when active.
SESSION_IDLE_SECONDS = 30 * 60
SESSION_MAX_SECONDS = 12 * 60 * 60


@app.before_request
def load_user():
    g.doctor = None
    if "doctor_id" in session:
        g.doctor = (
            db()
            .execute("SELECT * FROM doctors WHERE id=?", (session["doctor_id"],))
            .fetchone()
        )
        if g.doctor is None:
            session.clear()
        elif g.doctor["session_version"] != session.get("session_version", 0):
            session.clear()
            g.doctor = None
        else:
            now = epoch()
            # A missing time (session from before this check) counts as expired.
            idle = now - session.get("last_seen", 0) > SESSION_IDLE_SECONDS
            too_old = now - session.get("login_at", 0) > SESSION_MAX_SECONDS
            if idle or too_old:
                session.clear()
                g.doctor = None
                flash("Your session has expired. Please sign in again.", "info")
            else:
                session["last_seen"] = now


def login_required(f):
    @wraps(f)
    def wrapper(*a, **k):
        if g.doctor is None:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*a, **k)

    return wrapper


def password_problems(pw):
    p = []
    if len(pw) < 10:
        p.append("at least 10 characters")
    if not re.search(r"[a-z]", pw):
        p.append("a lowercase letter")
    if not re.search(r"[A-Z]", pw):
        p.append("an uppercase letter")
    if not re.search(r"\d", pw):
        p.append("a digit")
    if not re.search(r"[^\w\s]", pw):
        p.append("a special character")
    return p


# no underscore: the password rule does not count it as a symbol
def suggest_password():
    """Random 14-character password with lower case, upper case, digit and symbol."""
    lower = "abcdefghijklmnopqrstuvwxyz"
    upper = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    digits = "0123456789"
    # no underscore: the password rule does not count it as a symbol
    symbols = "!#$%&*?@-+="
    chars = [
        secrets.choice(lower),
        secrets.choice(upper),
        secrets.choice(digits),
        secrets.choice(symbols),
    ]
    pool = lower + upper + digits + symbols
    chars += [secrets.choice(pool) for _ in range(10)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def send_mail(to, subject, body):
    c = app.config
    if not c["SMTP_HOST"]:
        # Demo mode: no mail server, so the console is the only place to see the email (on this computer).
        print(f"\n=== MAIL to {to} :: {subject}\n{body}\n===========\n", flush=True)
        return False
    # Real email mode: never print the body. It contains confirmation or reset links, which work like keys
    # to the account, and console output ends up in server logs.
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = c["MAIL_FROM"], to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(c["SMTP_HOST"], c["SMTP_PORT"], timeout=10) as s:
            s.starttls()
            if c["SMTP_USER"]:
                s.login(c["SMTP_USER"], c["SMTP_PASS"])
            s.send_message(msg)
        print(f"Mail sent: {subject}", flush=True)
        return True
    except Exception as e:
        print("SMTP error:", e)
        return False


def send_mail_async(to, subject, body):
    threading.Thread(target=send_mail, args=(to, subject, body), daemon=True).start()


def is_local_request():
    return request.remote_addr in ("127.0.0.1", "::1")


def make_token(doctor_id, purpose, hours):
    t = secrets.token_urlsafe(32)
    db().execute(
        "DELETE FROM tokens WHERE doctor_id=? AND purpose=?", (doctor_id, purpose)
    )
    db().execute(
        "INSERT INTO tokens VALUES(?,?,?,?)",
        (
            t,
            doctor_id,
            purpose,
            (datetime.utcnow() + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    db().commit()
    return t


def use_token(token, purpose):
    r = (
        db()
        .execute("SELECT * FROM tokens WHERE token=? AND purpose=?", (token, purpose))
        .fetchone()
    )
    if not r or r["expires_at"] < now():
        return None
    return r


# ------------------------------------------------------------------ static pages
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/ehr-info")
def ehr_info():
    return render_template("ehr_info.html")


@app.route("/about")
def about():
    return render_template("about.html")


# ------------------------------------------------------------------ auth
@app.route("/register", methods=["GET", "POST"])
def register():
    suggestion = suggest_password()
    if request.method == "POST":
        f = {
            k: request.form.get(k, "").strip()
            for k in ("full_name", "username", "email", "specialty")
        }
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")

        errs = {}

        if not f["full_name"]:
            errs["full_name"] = "Full name is required."
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", f["username"]):
            errs["username"] = "Username: 3-30 letters, digits, . _ -"
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f["email"]):
            errs["email"] = "Enter a valid email address, like name@example.com."

        prob = password_problems(pw)
        if prob:
            errs["password"] = "Password needs " + ", ".join(prob) + "."
        if pw != pw2:
            errs["password2"] = "Passwords do not match."

        if not errs:
            # Hash before deciding which path to take: hashing is deliberately slow, so
            # both paths take the same time and the response time does not reveal
            # whether the email is already registered.
            pw_hash = generate_password_hash(pw)
            taken_username = (
                db()
                .execute(
                    "SELECT 1 FROM doctors WHERE lower(username)=lower(?)",
                    (f["username"],),
                )
                .fetchone()
            )
            existing_email = (
                db()
                .execute("SELECT * FROM doctors WHERE email=?", (f["email"].lower(),))
                .fetchone()
            )

            if taken_username:
                errs["username"] = "Username is already registered."
            elif existing_email:
                body = f"Hello Dr. {existing_email['full_name']},\n\nSomeone tried to register with your address. If this was you, sign in or reset your password."
                send_mail_async(existing_email["email"], "Registration attempt", body)
                flash(
                    f"An email was sent to {f['email']}.", "success"
                )  # same text as for a new email
                return redirect(url_for("login"))

        if errs:
            return render_template(
                "register.html", f=f, suggestion=suggestion, errs=errs
            )

        cur = db().execute(
            "INSERT INTO doctors(username,email,full_name,specialty,password_hash,created_at) VALUES(?,?,?,?,?,?)",
            (
                f["username"],
                f["email"].lower(),
                f["full_name"],
                f["specialty"],
                pw_hash,
                now(),
            ),
        )
        db().commit()
        t = make_token(cur.lastrowid, "confirm", 48)
        link = url_for("confirm", token=t, _external=True)
        body = f"Hello Dr. {f['full_name']},\n\nconfirm your registration:\n{link}\n\nValid for 48 hours."
        send_mail_async(f["email"], "Confirm your EHR account", body)

        if not app.config["SMTP_HOST"] and is_local_request():
            flash(
                Markup(
                    'Demo mode (no SMTP configured). Email link: <a href="{0}">{0}</a>'
                ).format(link),
                "info",
            )
        else:
            flash(f"An email was sent to {f['email']}.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", f={}, suggestion=suggestion, errs={})


@app.route("/confirm/<token>")
def confirm(token):
    r = use_token(token, "confirm")
    if not r:
        flash("This confirmation link is invalid or expired.", "danger")
        return redirect(url_for("login"))
    db().execute("UPDATE doctors SET confirmed=1 WHERE id=?", (r["doctor_id"],))
    db().execute("DELETE FROM tokens WHERE token=?", (token,))
    db().commit()
    flash("Email confirmed. You can sign in now.", "success")
    return redirect(url_for("login"))


def safe_next(nxt):
    """Page to open after login: the ?next= page if it is on this site, otherwise the
    patient list.

    Rejected: other sites ("//host", "https://host"), backslashes (some browsers read
    "/\\" like "//") and control characters such as tab and newline. Browsers drop tabs
    and newlines from an address, so "/<tab>/evil.example" would become
    "//evil.example"; a newline in a redirect header crashes the response.
    """
    on_this_site = nxt.startswith("/") and not nxt.startswith("//")
    has_control_char = any(ord(ch) < 32 or ord(ch) == 127 for ch in nxt)
    no_tricks = "\\" not in nxt and not has_control_char
    return nxt if on_this_site and no_tricks else url_for("patients")


@app.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", key_func=limit_key, methods=["POST"])
def login():
    errs = {}  # field name -> message; login.html prints each one under its field
    if request.method == "POST":
        u, pw = (
            request.form.get("username", "").strip(),
            request.form.get("password", ""),
        )
        d = (
            db()
            .execute(
                "SELECT * FROM doctors WHERE lower(username)=lower(?) OR email=?",
                (u, u.lower()),
            )
            .fetchone()
        )

        pw_hash = d["password_hash"] if d else DUMMY_HASH
        valid = check_password_hash(pw_hash, pw)

        if not d or not valid:
            errs["password"] = "Wrong username or password."
        elif not d["confirmed"]:
            errs["username"] = (
                "Please confirm your email address first (check your inbox)."
            )
        else:
            session.clear()
            session["doctor_id"] = d["id"]
            session["session_version"] = d["session_version"] or 0
            session["login_at"] = session["last_seen"] = epoch()
            nxt = request.args.get("next", "")
            return redirect(safe_next(nxt))
    return render_template("login.html", errs=errs)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("index"))


@app.route("/forgot", methods=["GET", "POST"])
@limiter.limit("5 per minute", key_func=limit_key, methods=["POST"])
def forgot():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        d = db().execute("SELECT * FROM doctors WHERE email=?", (email,)).fetchone()
        if d:
            t = make_token(d["id"], "reset", 1)
            link = url_for("reset", token=t, _external=True)
            body = f"Hello Dr. {d['full_name']},\n\nreset your password:\n{link}\n\nValid for 1 hour."
            send_mail_async(email, "Reset your EHR password", body)

            if not app.config["SMTP_HOST"] and is_local_request():
                flash(
                    Markup(
                        'Demo mode (no SMTP configured). Email link: <a href="{0}">{0}</a>'
                    ).format(link),
                    "info",
                )
        flash("If this address is registered, a reset link has been sent.", "info")
        return redirect(url_for("login"))
    return render_template("forgot.html", errs={})


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    r = use_token(token, "reset")
    if not r:
        flash("This reset link is invalid or expired.", "danger")
        return redirect(url_for("forgot"))
    errs = {}
    if request.method == "POST":
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")
        prob = password_problems(pw)
        if prob:
            errs["password"] = "Password needs " + ", ".join(prob) + "."
        if pw != pw2:
            errs["password2"] = "Passwords do not match."
        if not errs:
            # confirmed=1: the reset link went to the account's mailbox, which is what the confirmation
            # link proves. Otherwise an account whose 48 h confirmation link ran out is locked forever.
            db().execute(
                "UPDATE doctors SET password_hash=?, confirmed=1, session_version = session_version + 1 WHERE id=?",
                (generate_password_hash(pw), r["doctor_id"]),
            )
            db().execute("DELETE FROM tokens WHERE token=?", (token,))
            db().commit()
            flash("Password updated. Please sign in.", "success")
            return redirect(url_for("login"))
    return render_template(
        "reset.html", token=token, suggestion=suggest_password(), errs=errs
    )


# ------------------------------------------------------------------ EHR CRUD
ALLERGY_OPTS = [
    "Penicillin",
    "Sulfonamides",
    "NSAIDs",
    "Latex",
    "Pollen",
    "Nuts",
    "Contrast media",
]
IMMUNIZATION_OPTS = [
    "COVID-19",
    "Influenza",
    "Tetanus",
    "MMR",
    "Hepatitis B",
    "HPV",
    "Pneumococcal",
]
GENDERS = ["Female", "Male", "Diverse"]


def own_patient_or_404(pid):
    p = (
        db()
        .execute(
            "SELECT * FROM patients WHERE id=? AND doctor_id=?", (pid, g.doctor["id"])
        )
        .fetchone()
    )
    if p is None:
        abort(404)
    return p


# Limits for vital signs: (lowest, highest) physically possible value, not normal values.
# Used by the server check in parse_patient_form() and by the patient form (min/max), so
# browser and server always use the same limits.
VITAL_LIMITS = {
    "weight_kg": (0.3, 500),
    "height_cm": (20, 260),
    "bp_sys": (40, 300),
    "bp_dia": (20, 200),
    "heart_rate": (20, 300),
}
app.jinja_env.globals["VITAL_LIMITS"] = VITAL_LIMITS


# -----------------------------------------------------------Image content validation using magic numbers
def image_kind(head):
    """Return "png", "jpg", "gif" or "webp" from the first 12 bytes of a file, or None.

    The file ending is chosen by the uploader and proves nothing: an HTML page renamed to
    .png would still be HTML. Every image format starts with fixed bytes (its "magic
    number"), so the content shows what the file really is.
    """
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def parse_patient_form(old_image=None):
    """Read and validate the patient form.

    Returns (data, errs). errs maps a field name to ONE message (the first problem
    found for that field); patient_form.html prints it directly under that field.
    An empty errs means the input is valid.
    """
    r, errs = request.form, {}

    def bad(field, msg):
        errs.setdefault(field, msg)

    d = {
        k: r.get(k, "").strip()
        for k in (
            "first_name",
            "last_name",
            "dob",
            "gender",
            "phone",
            "insurance_no",
            "medical_history",
            "medications",
            "lab_results",
            "billing_info",
            "billing_status",
            "image_caption",
            "weight_kg",
            "height_cm",
            "bp_sys",
            "bp_dia",
            "heart_rate",
        )
    }

    for k, max_len in [
        ("first_name", 100),
        ("last_name", 100),
        ("phone", 30),
        ("insurance_no", 30),
        ("image_caption", 200),
    ]:
        if len(d[k]) > max_len:
            bad(k, f"{k.replace('_', ' ').title()} is too long (max {max_len}).")

    for k in ("medical_history", "medications", "lab_results", "billing_info"):
        if len(d[k]) > 2000:
            bad(k, f"{k.replace('_', ' ').title()} is too long (max 2000).")

    if not d["first_name"]:
        bad("first_name", "First name is required.")
    if not d["last_name"]:
        bad("last_name", "Last name is required.")

    if d["phone"] and not re.fullmatch(r"^[0-9\+\-\(\) ]+$", d["phone"]):
        bad("phone", "Phone number contains invalid characters.")

    try:
        dob_date = datetime.strptime(d["dob"], "%Y-%m-%d")
        if dob_date > datetime.now():
            bad("dob", "Date of birth cannot be in the future.")
        elif dob_date.year < 1900:
            bad("dob", "Date of birth cannot be before 1900.")
    except ValueError:
        bad("dob", "Date of birth is required (YYYY-MM-DD).")

    if d["gender"] not in GENDERS:
        bad("gender", "Please choose a gender.")

    if not d["billing_status"]:
        d["billing_status"] = "open"
    elif d["billing_status"] not in ("open", "paid", "insurance"):
        bad("billing_status", "Invalid billing status.")

    def validate_num(field, display_name, lo, hi, is_int=False):
        val_str = d[field]
        if not val_str:
            return None
        try:
            val_clean = val_str.replace(",", ".")
            x = float(val_clean)
            if math.isnan(x) or math.isinf(x):
                raise ValueError()
            if is_int and not x.is_integer():
                raise ValueError()
            if x < lo or x > hi:
                raise ValueError()
            return int(x) if is_int else x
        except ValueError:
            bad(field, f"{display_name}: {val_str} is not valid.")
            return val_str  # keep what was typed, so the form shows it again and it can be corrected

    d["weight_kg"] = validate_num(
        "weight_kg", "Weight (kg)", *VITAL_LIMITS["weight_kg"]
    )
    d["height_cm"] = validate_num(
        "height_cm", "Height (cm)", *VITAL_LIMITS["height_cm"]
    )
    d["bp_sys"] = validate_num(
        "bp_sys", "Systolic BP", *VITAL_LIMITS["bp_sys"], is_int=True
    )
    d["bp_dia"] = validate_num(
        "bp_dia", "Diastolic BP", *VITAL_LIMITS["bp_dia"], is_int=True
    )
    d["heart_rate"] = validate_num(
        "heart_rate", "Heart rate (bpm)", *VITAL_LIMITS["heart_rate"], is_int=True
    )

    sys_provided = bool(d.get("bp_sys"))
    dia_provided = bool(d.get("bp_dia"))

    if sys_provided != dia_provided:
        # the message goes under the box that is still EMPTY
        bad(
            "bp_dia" if sys_provided else "bp_sys",
            "Both blood pressure values must be provided.",
        )
    elif sys_provided and dia_provided:
        if isinstance(d["bp_sys"], int) and isinstance(d["bp_dia"], int):
            if d["bp_sys"] <= d["bp_dia"]:
                bad("bp_sys", "Systolic BP must be higher than Diastolic BP.")

    d["allergies"] = ",".join(a for a in r.getlist("allergies") if a in ALLERGY_OPTS)
    d["immunizations"] = ",".join(
        a for a in r.getlist("immunizations") if a in IMMUNIZATION_OPTS
    )

    # Default = keep the current image. (Before, a rejected file type returned without this key
    # and the routes crashed with KeyError: 'image_file' -> HTTP 500.)
    d["image_file"] = old_image
    img_file = request.files.get("image")
    if img_file and img_file.filename:
        ext = img_file.filename.rsplit(".", 1)[-1].lower()
        kind = image_kind(img_file.stream.read(12))
        img_file.stream.seek(0)  # back to the start, so save() writes the whole file
        if ext not in ALLOWED_IMG:
            bad("image", "Image must be PNG, JPG, GIF or WEBP.")
        elif kind is None:
            bad("image", "The file is not a valid PNG, JPG, GIF or WEBP image.")
        else:
            name = f"{uuid.uuid4().hex}.{kind}"  # ending from the content, not the name
            img_file.save(os.path.join(app.config["UPLOAD_DIR"], secure_filename(name)))
            d["image_file"] = name

    return d, errs


COLS = [
    "first_name",
    "last_name",
    "dob",
    "gender",
    "phone",
    "insurance_no",
    "medical_history",
    "medications",
    "allergies",
    "immunizations",
    "lab_results",
    "weight_kg",
    "height_cm",
    "bp_sys",
    "bp_dia",
    "heart_rate",
    "billing_info",
    "billing_status",
    "image_file",
    "image_caption",
]


def age(dob):
    try:
        b = datetime.strptime(dob, "%Y-%m-%d")
        t = datetime.now()
        return t.year - b.year - ((t.month, t.day) < (b.month, b.day))
    except Exception:
        return None


app.jinja_env.globals["age"] = age
app.jinja_env.filters["split"] = lambda s: [x for x in (s or "").split(",") if x]


def bmi(p):
    if p["weight_kg"] and p["height_cm"]:
        return round(p["weight_kg"] / (p["height_cm"] / 100) ** 2, 1)


app.jinja_env.globals["bmi"] = bmi


@app.route("/patients")
@login_required
def patients():
    q = request.args.get("q", "").strip()
    sql, args = "SELECT * FROM patients WHERE doctor_id=?", [g.doctor["id"]]
    if q:
        sql += " AND (first_name LIKE ? OR last_name LIKE ? OR insurance_no LIKE ?)"
        args += [f"%{q}%"] * 3
    rows = db().execute(sql + " ORDER BY last_name, first_name", args).fetchall()
    return render_template("patients.html", rows=rows, q=q)


@app.route("/patients/new", methods=["GET", "POST"])
@login_required
def patient_create():
    if request.method == "POST":
        d, errs = parse_patient_form()
        if errs:
            if d["image_file"]:
                try:
                    os.remove(os.path.join(app.config["UPLOAD_DIR"], d["image_file"]))
                except OSError:
                    pass
            d["image_file"] = None
            return render_template(
                "patient_form.html",
                p=d,
                mode="new",
                A=ALLERGY_OPTS,
                I=IMMUNIZATION_OPTS,
                G=GENDERS,
                errs=errs,
            )
        db().execute(
            f"INSERT INTO patients(doctor_id,{','.join(COLS)},created_at,updated_at) VALUES(?,{','.join('?' * len(COLS))},?,?)",
            [g.doctor["id"]] + [d.get(c) for c in COLS] + [now(), now()],
        )
        db().commit()
        flash("Patient record created.", "success")
        return redirect(url_for("patients"))
    return render_template(
        "patient_form.html",
        p={},
        mode="new",
        A=ALLERGY_OPTS,
        I=IMMUNIZATION_OPTS,
        G=GENDERS,
        errs={},
    )


@app.route("/patients/<int:pid>")
@login_required
def patient_view(pid):
    return render_template("patient_view.html", p=own_patient_or_404(pid))


@app.route("/patients/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def patient_edit(pid):
    old = own_patient_or_404(pid)
    if request.method == "POST":
        d, errs = parse_patient_form(old["image_file"])

        img_file = request.files.get("image")
        if request.form.get("remove_image") and (not img_file or not img_file.filename):
            d["image_file"] = None

        if errs:
            if d["image_file"] and d["image_file"] != old["image_file"]:
                try:
                    os.remove(os.path.join(app.config["UPLOAD_DIR"], d["image_file"]))
                except OSError:
                    pass
            d["image_file"] = old["image_file"]
            d["id"] = pid
            return render_template(
                "patient_form.html",
                p=d,
                mode="edit",
                A=ALLERGY_OPTS,
                I=IMMUNIZATION_OPTS,
                G=GENDERS,
                errs=errs,
            )

        db().execute(
            f"UPDATE patients SET {','.join(c + '=?' for c in COLS)}, updated_at=? WHERE id=? AND doctor_id=?",
            [d.get(c) for c in COLS] + [now(), pid, g.doctor["id"]],
        )
        db().commit()
        if old["image_file"] and d["image_file"] != old["image_file"]:
            try:
                os.remove(os.path.join(app.config["UPLOAD_DIR"], old["image_file"]))
            except OSError:
                pass
        flash("Patient record updated.", "success")
        return redirect(url_for("patient_view", pid=pid))
    return render_template(
        "patient_form.html",
        p=dict(old),
        mode="edit",
        A=ALLERGY_OPTS,
        I=IMMUNIZATION_OPTS,
        G=GENDERS,
        errs={},
    )


@app.route("/patients/<int:pid>/delete", methods=["POST"])
@login_required
def patient_delete(pid):
    p = own_patient_or_404(pid)
    # Delete DB row first so if it fails, we don't lose the image
    db().execute(
        "DELETE FROM patients WHERE id=? AND doctor_id=?", (pid, g.doctor["id"])
    )
    db().commit()
    if p["image_file"]:
        try:
            os.remove(os.path.join(app.config["UPLOAD_DIR"], p["image_file"]))
        except OSError:
            pass
    flash("Patient record deleted.", "info")
    return redirect(url_for("patients"))


@app.route("/patients/<int:pid>/image")
@login_required
def patient_image(pid):
    p = own_patient_or_404(pid)
    if not p["image_file"]:
        abort(404)
    return send_from_directory(app.config["UPLOAD_DIR"], p["image_file"])


# ------------------------------------------------------------------ SUS evaluation
SUS_ITEMS = [
    "I think that I would like to use this system frequently.",
    "I found the system unnecessarily complex.",
    "I thought the system was easy to use.",
    "I think that I would need the support of a technical person to be able to use this system.",
    "I found the various functions in this system were well integrated.",
    "I thought there was too much inconsistency in this system.",
    "I would imagine that most people would learn to use this system very quickly.",
    "I found the system very cumbersome to use.",
    "I felt very confident using the system.",
    "I needed to learn a lot of things before I could get going with this system.",
]


def sus_score(a):
    return sum((x - 1) if i % 2 == 0 else (5 - x) for i, x in enumerate(a)) * 2.5


def sus_grade(s):
    return (
        "A+ (best imaginable)"
        if s >= 84.1
        else "A (excellent)"
        if s >= 80.8
        else "B (good)"
        if s >= 68
        else "C (okay, around average)"
        if s >= 51.7
        else "D/F (poor)"
    )


app.jinja_env.globals["sus_grade"] = sus_grade


@app.route("/sus", methods=["GET", "POST"])
def sus():
    if request.method == "POST":
        a, errs = [], {}
        for i in range(
            1, 11
        ):  # check every question, so each open one gets its own message
            try:
                v = int(request.form[f"q{i}"])
                assert 1 <= v <= 5
                a.append(v)
            except Exception:
                errs[f"q{i}"] = "Please choose a rating from 1 to 5."
        if errs:
            return render_template(
                "sus.html", items=SUS_ITEMS, errs=errs, f=request.form
            )  # f: keeps the answers already given
        db().execute(
            "INSERT INTO sus_responses(participant,q1,q2,q3,q4,q5,q6,q7,q8,q9,q10,score,comment,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [request.form.get("participant", "").strip()[:60]]
            + a
            + [sus_score(a), request.form.get("comment", "").strip()[:1000], now()],
        )
        db().commit()
        flash("Thank you! Your answers were saved.", "success")
        return redirect(url_for("sus_results"))
    return render_template("sus.html", items=SUS_ITEMS, errs={}, f={})


@app.route("/sus/results")
def sus_results():
    rows = db().execute("SELECT * FROM sus_responses ORDER BY id").fetchall()
    mean = round(sum(r["score"] for r in rows) / len(rows), 1) if rows else None
    return render_template("sus_results.html", rows=rows, mean=mean, items=SUS_ITEMS)


# ------------------------------------------------------------------ errors
@app.errorhandler(404)
def e404(e):
    return render_template(
        "error.html",
        code=404,
        msg="That page or record does not exist, or it belongs to another doctor.",
    ), 404


@app.errorhandler(400)
def e400(e):
    return render_template(
        "error.html", code=400, msg=getattr(e, "description", "Bad request.")
    ), 400


@app.errorhandler(413)
def e413(e):
    return render_template(
        "error.html", code=413, msg="The uploaded file is larger than 5 MB."
    ), 413


init_db()

if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=5000)

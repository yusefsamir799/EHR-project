"""
EHR Application of Health Informatics  (THD, Prof. Dr. Mouzhi Ge)
Backend: Python + Flask + SQLite.  Frontend: HTML5, CSS3, Bootstrap 5, flatpickr.
Written from scratch; viewpoint = the doctor.
"""

import math, os, re, secrets, smtplib, sqlite3, uuid
from datetime import datetime, timedelta
from email.message import EmailMessage
from functools import wraps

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

BASE = os.path.abspath(os.path.dirname(__file__))
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
    DATABASE=os.environ.get("EHR_DB", os.path.join(BASE, "ehr.db")),
    UPLOAD_DIR=os.path.join(BASE, "uploads"),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,  # 5 MB upload limit
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # SMTP (optional). Without it, links are printed to the console AND shown
    # on screen in "demo mode" so the project can be demonstrated offline.
    SMTP_HOST=os.environ.get("SMTP_HOST", ""),
    SMTP_PORT=int(os.environ.get("SMTP_PORT", "587")),
    SMTP_USER=os.environ.get("SMTP_USER", ""),
    SMTP_PASS=os.environ.get("SMTP_PASS", ""),
    MAIL_FROM=os.environ.get("MAIL_FROM", "ehr@localhost"),
)
os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
ALLOWED_IMG = {"png", "jpg", "jpeg", "gif", "webp"}

# ------------------------------------------------------------------ database
SCHEMA = """
CREATE TABLE IF NOT EXISTS doctors(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  email TEXT UNIQUE NOT NULL,
  full_name TEXT NOT NULL,
  specialty TEXT,
  password_hash TEXT NOT NULL,
  confirmed INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens(
  token TEXT PRIMARY KEY,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
  purpose TEXT NOT NULL,              -- 'confirm' | 'reset'
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS patients(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
  -- demographics
  first_name TEXT NOT NULL, last_name TEXT NOT NULL,
  dob TEXT NOT NULL, gender TEXT NOT NULL,
  phone TEXT, insurance_no TEXT,
  -- medical history / medication / allergies / immunization
  medical_history TEXT, medications TEXT,
  allergies TEXT,                      -- comma separated checkbox values
  immunizations TEXT,                  -- comma separated checkbox values
  -- lab / vitals / statistics
  lab_results TEXT,
  weight_kg REAL, height_cm REAL, bp_sys INTEGER, bp_dia INTEGER, heart_rate INTEGER,
  -- billing
  billing_info TEXT, billing_status TEXT DEFAULT 'open',
  -- radiology image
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
        if not secrets.compare_digest(
            request.form.get("_csrf", ""), session.get("_csrf", "x")
        ):
            abort(400, "Invalid or missing CSRF token.")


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


# Hash of a random password, made with the same method and cost as real password hashes.
# Used by login() for unknown users so every login attempt takes about the same time.
DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(16))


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


def suggest_password():
    words = [
        "Cedar",
        "Falcon",
        "Marble",
        "Harbor",
        "Lantern",
        "Orchid",
        "Summit",
        "Willow",
        "Copper",
        "Meadow",
        "Tundra",
        "Saffron",
    ]
    return f"{secrets.choice(words)}-{secrets.choice(words)}-{secrets.randbelow(90) + 10}{secrets.choice('!#$%&*?')}"


def send_mail(to, subject, body):
    """Returns True when really sent via SMTP, False in demo mode."""
    print(f"\n=== MAIL to {to} :: {subject}\n{body}\n===========\n", flush=True)
    c = app.config
    if not c["SMTP_HOST"]:
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = c["MAIL_FROM"], to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(c["SMTP_HOST"], c["SMTP_PORT"], timeout=10) as s:
            s.starttls()
            if c["SMTP_USER"]:
                s.login(c["SMTP_USER"], c["SMTP_PASS"])
            s.send_message(msg)
        return True
    except Exception as e:
        print("SMTP error:", e)
        return False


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
        errors ,errs = [],{} # errs: per-field messages shown under the field    
        if not f["full_name"]: errors.append("Full name is required.")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", f["username"]): errors.append("Username: 3-30 letters, digits, . _ -")
        # if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f["email"]): errors.append("Enter a valid email address.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f["email"]):
            errors.append("Enter a valid email address.")
            errs["email"] = "Enter a valid email address, like name@example.com."
        # -----------------------------------------------------------------------
        errors = []
        if not f["full_name"]:
            errors.append("Full name is required.")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", f["username"]):
            errors.append("Username: 3-30 letters, digits, . _ -")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f["email"]):
            errors.append("Enter a valid email address.")
            errs["email"] = "Enter a valid email address, like name@example.com."
        # -----------------------------------------------------------------------
        prob = password_problems(pw)
        if prob:
            errors.append("Password needs " + ", ".join(prob) + ".")
        if pw != pw2:
            errors.append("Passwords do not match.")
        if not errors:
            if (
                db()
                .execute(
                    "SELECT 1 FROM doctors WHERE lower(username)=lower(?) OR email=?",
                    (f["username"], f["email"].lower()),
                )
                .fetchone()
            ):
                errors.append("Username or email is already registered.")
        if errors:
            for e in errors: flash(e, "danger")
            return render_template("register.html", f=f, suggestion=suggestion, errs=errs)
            for e in errors:
                flash(e, "danger")
            return render_template("register.html", f=f, suggestion=suggestion)
        cur = db().execute(
            "INSERT INTO doctors(username,email,full_name,specialty,password_hash,created_at) VALUES(?,?,?,?,?,?)",
            (
                f["username"],
                f["email"].lower(),
                f["full_name"],
                f["specialty"],
                generate_password_hash(pw),
                now(),
            ),
        )
        db().commit()
        t = make_token(cur.lastrowid, "confirm", 48)
        link = url_for("confirm", token=t, _external=True)
        mail_and_flash(
            f["email"],
            "Confirm your EHR account",
            f"Hello Dr. {f['full_name']},\n\nconfirm your registration:\n{link}\n\nValid for 48 hours.",
            link,
        )
        return redirect(url_for("login"))
    return render_template("register.html", f={}, suggestion=suggestion)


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


@app.route("/login", methods=["GET", "POST"])
def login():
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
        # Always run the (deliberately slow) hash check, also for unknown users, so the response time
        # does not reveal whether an account exists. Unknown users are checked against DUMMY_HASH.
        password_ok = check_password_hash(d["password_hash"] if d else DUMMY_HASH, pw)
        if not d or not password_ok:
            flash("Wrong username or password.", "Danger")
            flash("Wrong username or password.", "Danger")
        elif not d["confirmed"]:
            flash("Please confirm your email address first (check your inbox).", "Warning")
            flash(
                "Please confirm your email address first (check your inbox).", "warning"
            )
        else:
            session.clear()
            session["doctor_id"] = d["id"]
            nxt = request.args.get("next", "")
            return redirect(
                nxt
                if nxt.startswith("/") and not nxt.startswith("//")
                else url_for("patients")
            )
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("index"))


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        d = db().execute("SELECT * FROM doctors WHERE email=?", (email,)).fetchone()
        if d:
            t = make_token(d["id"], "reset", 1)
            link = url_for("reset", token=t, _external=True)
            body = f"Hello Dr. {d['full_name']},\n\nreset your password:\n{link}\n\nValid for 1 hour."
            if not send_mail(email, "Reset your EHR password", body):
                show_demo_link(link)
        flash("If this address is registered, a reset link has been sent.", "info")
        return redirect(url_for("login"))
    return render_template("forgot.html")


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    r = use_token(token, "reset")
    if not r:
        flash("This reset link is invalid or expired.", "danger")
        return redirect(url_for("forgot"))
    if request.method == "POST":
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")
        prob = password_problems(pw)
        if prob or pw != pw2:
            flash(
                ("Password needs " + ", ".join(prob) + ".")
                if prob
                else "Passwords do not match.",
                "danger",
            )
        else:
            db().execute(
                "UPDATE doctors SET password_hash=? WHERE id=?",
                (generate_password_hash(pw), r["doctor_id"]),
            )
            db().execute("DELETE FROM tokens WHERE token=?", (token,))
            db().commit()
            flash("Password updated. Please sign in.", "success")
            return redirect(url_for("login"))
    return render_template("reset.html", token=token, suggestion=suggest_password())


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

BILLING_STATUSES = ["open", "paid", "insurance"]


def own_patient_or_404(pid):
    """Access control: a doctor may only touch his/her own patients."""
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


def num(v, cast=float, lo=None, hi=None):
    """Convert a vital-sign form field to a number and validate it.

    Returns None for an empty field (vital signs are optional).
    Raises ValueError(original text) if the value is not a usable number,
    so parse_patient_form can name the bad input in its error message.
    cast=int is used for values that are measured as whole numbers
    (blood pressure, heart rate); cast=float for weight and height.
    """
    # Form values are always text. Accept the German decimal comma ("72,5").
    v = (v or "").strip().replace(",", ".")
    if not v:
        return None  # not measured: stored as NULL

    try:
        x = float(v)
    except ValueError:
        raise ValueError(v)  # e.g. "abc"

    # float() also accepts "nan" and "inf". nan compares False with every
    # number, so it would slip through the range check below and end up
    # in the record (and in the BMI). Reject both explicitly.
    if not math.isfinite(x):
        raise ValueError(v)

    # Blood pressure and heart rate are recorded as whole numbers.
    # Reject decimals instead of silently cutting them (72.5 -> 72),
    # so the record never contains a value the doctor did not enter.
    if cast is int:
        if not x.is_integer():
            raise ValueError(v)
        x = int(x)

        # Hard limits: values outside are physically impossible (typos),
    # not merely abnormal. Abnormal but real values must still be saved.
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ValueError(v)
    return x


def save_image(file, old=None):
    if not file or not file.filename:
        return old, None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_IMG:
        return old, "Image must be PNG, JPG, GIF or WEBP."
    name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(app.config["UPLOAD_DIR"], secure_filename(name)))
    return name, None


TEXT_LIMITS = [  # (form field, label for the message, maximum characters)
    ("first_name", "First name", 100),
    ("last_name", "Last name", 100),
    ("phone", "Phone", 30),
    ("insurance_no", "Insurance number", 30),
    ("medical_history", "Medical history", 2000),
    ("medications", "Medications", 2000),
    ("lab_results", "Lab results", 2000),
    ("billing_info", "Billing info", 2000),
    ("image_caption", "Image caption", 200),
]
PHONE_RE = re.compile(r"[0-9 +()/-]+")

# Maximum lengths per text field: (form field, label for the message, max characters).
# They keep records readable, stop accidental pastes of huge text and limit
# database growth. Names allow 100 characters for long or double names; free-text
# medical fields allow 2000 (about one page).
TEXT_LIMITS = [
    ("first_name", "First name", 100),
    ("last_name", "Last name", 100),
    ("phone", "Phone", 30),
    ("insurance_no", "Insurance number", 30),
    ("medical_history", "Medical history", 2000),
    ("medications", "Medications", 2000),
    ("lab_results", "Lab results", 2000),
    ("billing_info", "Billing info", 2000),
    ("image_caption", "Image caption", 200),
]

# Phone numbers: digits plus the separators used in real numbers,
# e.g. "+49 (991) 3615-0" or "0991/3615". Letters are rejected.
PHONE_RE = re.compile(r"[0-9 +()/-]+")

# Vital signs: (form field, label for the message, number type, lowest, highest).
# The limits are physically possible values, not normal values (see TESTING.md 5.3).
VITALS = [
    ("weight_kg", "Weight (kg)", float, 0.3, 500),
    ("height_cm", "Height (cm)", float, 20, 260),
    ("bp_sys", "Systolic blood pressure (mmHg)", int, 40, 300),
    ("bp_dia", "Diastolic blood pressure (mmHg)", int, 20, 200),
    ("heart_rate", "Heart rate (bpm)", int, 20, 300),
]


def parse_patient_form(old_image=None):
    """Read and validate the patient form.

    Returns (data, errors). If errors is not empty, the caller must not save
    anything and shows the form again with the messages.
    Rule: reject values that are impossible, accept values that are only
    abnormal (e.g. blood pressure 230/130 is a real emergency reading).
    """
    r, errors = request.form, []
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
        )
    }

    # Required fields
    for k in ("first_name", "last_name"):
        if not d[k]:
            errors.append(f"{k.replace('_', ' ').title()} is required.")

    # Date of birth: must be a real date in ISO format (what the date picker sends),
    # not in the future, and not before 1900 (older than any living person).
    try:
        born = datetime.strptime(d["dob"], "%Y-%m-%d")
        if born > datetime.now():
            errors.append("Date of birth cannot be in the future.")
        if born < datetime(1900, 1, 1):
            errors.append("Date of birth cannot be before 1900.")
    except ValueError:
        errors.append("Date of birth is required (YYYY-MM-DD).")

    # Radio button and dropdown: only the offered options are valid.
    if d["gender"] not in GENDERS:
        errors.append("Please choose a gender.")
    if not d["billing_status"]:
        d["billing_status"] = "open"  # not sent: use the default
    elif d["billing_status"] not in BILLING_STATUSES:
        errors.append("Please choose a billing status.")

    # Length limits for all text fields (see TEXT_LIMITS).
    for field, label, limit in TEXT_LIMITS:
        if len(d[field]) > limit:
            errors.append(f"{label} is too long (maximum {limit} characters).")

    # Phone is optional; if given, the whole text must match the allowed characters.
    if d["phone"] and not PHONE_RE.fullmatch(d["phone"]):
        errors.append("Phone may only contain digits, spaces and + ( ) / -")

    # Vital signs: type and range checks happen in num(). Each one is checked on its
    # own, so every wrong value is reported at once and nothing typed is lost.
    vitals_ok = True
    for field, label, cast, lo, hi in VITALS:
        raw = r.get(field, "").strip()
        try:
            d[field] = num(raw, cast, lo, hi)
        except ValueError:
            d[field] = raw  # keep the typed text so the doctor can correct it
            errors.append(f"{label}: {raw} is not valid.")
            vitals_ok = False
    if vitals_ok:
        # Only compare when all values are numbers (never None with a number).
        # A blood pressure reading always has two values: half a reading is
        # incomplete and cannot be interpreted.
        if (d["bp_sys"] is None) != (d["bp_dia"] is None):
            errors.append("Blood pressure needs both values (systolic and diastolic).")
        # Systolic (heart contracting) is always higher than diastolic
        # (heart relaxing). Equal or lower values are typos or swapped fields.
        elif d["bp_sys"] is not None and d["bp_sys"] <= d["bp_dia"]:
            errors.append("Systolic blood pressure must be higher than diastolic.")

    # Checkboxes: keep only the offered options, ignore anything else.
    d["allergies"] = ",".join(a for a in r.getlist("allergies") if a in ALLERGY_OPTS)
    d["immunizations"] = ",".join(
        a for a in r.getlist("immunizations") if a in IMMUNIZATION_OPTS
    )

    d["image_file"], err = save_image(request.files.get("image"), old_image)
    if err:
        errors.append(err)
    return d, errors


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
        d, errors = parse_patient_form()
        if errors:
            if d["image_file"]:
                try:
                    os.remove(os.path.join(app.config["UPLOAD_DIR"], d["image_file"]))
                except OSError:
                    pass
            d["image_file"] = None
            for e in errors:
                flash(e, "danger")
            return render_template(
                "patient_form.html",
                p=d,
                mode="new",
                A=ALLERGY_OPTS,
                I=IMMUNIZATION_OPTS,
                G=GENDERS,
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
        d, errors = parse_patient_form(old["image_file"])
        new_file = request.files.get("image")
        if request.form.get("remove_image") and not (new_file and new_file.filename):
            d["image_file"] = None
        if errors:
            if d["image_file"] and d["image_file"] != old["image_file"]:
                try:
                    os.remove(os.path.join(app.config["UPLOAD_DIR"], d["image_file"]))
                except OSError:
                    pass
            d["image_file"] = old["image_file"]
            for e in errors:
                flash(e, "danger")
            d["id"] = pid
            return render_template(
                "patient_form.html",
                p=d,
                mode="edit",
                A=ALLERGY_OPTS,
                I=IMMUNIZATION_OPTS,
                G=GENDERS,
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
    )


@app.route("/patients/<int:pid>/delete", methods=["POST"])
@login_required
def patient_delete(pid):
    p = own_patient_or_404(pid)
    # Delete the database row first. If that fails, nothing has changed and the
    # image is still there. Deleting the file cannot be undone, so it comes last.
    db().execute(
        "DELETE FROM patients WHERE id=? AND doctor_id=?", (pid, g.doctor["id"])
    )
    db().commit()
    if p["image_file"]:
        try:
            os.remove(os.path.join(app.config["UPLOAD_DIR"], p["image_file"]))
        except OSError:
            pass  # file missing or locked: the record is deleted; the orphan check removes leftovers
    flash("Patient record deleted.", "info")
    return redirect(url_for("patients"))


@app.route("/patients/<int:pid>/image")
@login_required
def patient_image(pid):
    p = own_patient_or_404(pid)  # images are protected by the same owner check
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
    """Brooke (1996): odd items -> (x-1); even items -> (5-x); sum * 2.5  (0..100)."""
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
        try:
            a = [int(request.form[f"q{i}"]) for i in range(1, 11)]
            assert all(1 <= x <= 5 for x in a)
        except Exception:
            flash("Please answer all 10 questions.", "danger")
            return render_template("sus.html", items=SUS_ITEMS)
        db().execute(
            "INSERT INTO sus_responses(participant,q1,q2,q3,q4,q5,q6,q7,q8,q9,q10,score,comment,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [request.form.get("participant", "").strip()[:60]]
            + a
            + [sus_score(a), request.form.get("comment", "").strip()[:1000], now()],
        )
        db().commit()
        flash("Thank you! Your answers were saved.", "success")
        return redirect(url_for("sus_results"))
    return render_template("sus.html", items=SUS_ITEMS)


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

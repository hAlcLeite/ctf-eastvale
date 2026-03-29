# app.py (patched)
from flask import (
    Flask, g, render_template, request, redirect, url_for, session,
    send_file, abort, Response, flash
)
import sqlite3
import hashlib, secrets, re, csv, base64, os
from config import DB_PATH, SECRET_KEY, ROBOTS_UA_TOKEN, UPLOADS_DIR
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from urllib.parse import unquote
from pathlib import Path, PurePosixPath
import logging
from werkzeug.utils import secure_filename

# -----------------------
# Basic filesystem setup
# -----------------------
# SUPPORT_DIR: keep it under project (persist as you decide via compose volumes)
SUPPORT_DIR = os.path.join(os.getcwd(), "support", "uploads", "upload")
os.makedirs(SUPPORT_DIR, exist_ok=True)

# ensure instance dir and uploads dir exist BEFORE app/db usage
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

ALLOWED_EXTS = {"csv", "pdf", "docx", "png", "jpg"}
logger = logging.getLogger("unirecords")
logger.setLevel(logging.INFO)
CHEEKY_MSG = "lol you are pushing your luck"

# -----------------------
# Flask + limiter config
# -----------------------
app = Flask(__name__)

# important Flask config keys
app.config["SECRET_KEY"] = SECRET_KEY
app.config["DATABASE"] = DB_PATH
app.config["UPLOADS_DIR"] = UPLOADS_DIR

# Explicitly set a storage URI for flask-limiter to avoid 'in-memory' warning.
# For development/CTF, memory:// is fine. For production use Redis or similar.
app.config.setdefault("RATELIMIT_STORAGE_URI", "memory://")

# create limiter and initialize
limiter = Limiter(key_func=get_remote_address)
limiter.init_app(app)

# resolve support path
SUPPORT_PATH = Path(SUPPORT_DIR).resolve()
ADMIN_B64 = "YWRtaW4="

# -----------------------
# DB helpers & init
# -----------------------
def get_db():
    db = getattr(g, "_db", None)
    if db is None:
        need_init = not os.path.exists(app.config["DATABASE"])
        db = g._db = sqlite3.connect(app.config["DATABASE"])
        db.row_factory = sqlite3.Row
        if need_init:
            init_db(db)
    return db

def init_db(db):
    """Create tables with the columns your app actually expects."""
    cur = db.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        email TEXT,
        password_hash TEXT,
        role TEXT,
        full_name TEXT
    );

    -- Expanded profiles table to match onboarding insert usage
    CREATE TABLE IF NOT EXISTS profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        first_name TEXT,
        last_name TEXT,
        dob TEXT,
        gender TEXT,
        program TEXT,
        year INTEGER,
        phone TEXT,
        address TEXT,
        city TEXT,
        country TEXT,
        previous_school TEXT,
        qualification TEXT,
        gpa TEXT,
        emergency_name TEXT,
        emergency_relation TEXT,
        emergency_phone TEXT
    );

    -- records table matches columns used elsewhere (file_path, year, type, visibility)
    CREATE TABLE IF NOT EXISTS records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        file_path TEXT,
        year INTEGER,
        type TEXT,
        visibility TEXT
    );

    -- admin tables used for seeding/CTF
    CREATE TABLE IF NOT EXISTS admin_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        note TEXT
    );
    CREATE TABLE IF NOT EXISTS admin_flags (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        flag TEXT
    );
    """)
    db.commit()

@app.teardown_appcontext
def close_db(exc):
    db = getattr(g, "_db", None)
    if db is not None:
        db.close()

# -----------------------
# Utilities & auth
# -----------------------
def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()

def login_required(f):
    from functools import wraps
    @wraps(f)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapped

def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    db = get_db()
    return db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

def decode_b64(s: str) -> str:
    try:
        return base64.b64decode(s.encode()).decode()
    except Exception:
        return None

# -----------------------
# Public endpoints
# -----------------------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/robots.txt")
def robots_txt():
    content = f"""User-agent: *
Disallow: /login
Disallow: /private

User-agent: {ROBOTS_UA_TOKEN}
Disallow: /admin
flag part 1
CCUBED_CTF{{1nf0_D1scl0sur3_REDACTED-SUFFIX}}"""
    return Response(content, mimetype="text/plain")

# -----------------------
# Records viewing/adding/editing
# -----------------------
@app.route("/records/<b64user>/<rid>")
@login_required
def view_record(b64user, rid):
    # special admin flag path intentionally present
    if b64user == ADMIN_B64 and str(rid) == "29":
        flag = None
        if os.path.exists(".env"):
            with open(".env") as f:
                for line in f:
                    if line.startswith("FLAG="):
                        flag = line.strip().split("=", 1)[1]
                        break
        if not flag:
            flag = "FLAG_NOT_FOUND"
        return flag, 200, {"Content-Type": "text/plain; charset=utf-8"}

    db = get_db()
    decoded_username = decode_b64(b64user)
    if decoded_username is None:
        abort(400, "Invalid user identifier")

    rec = db.execute("SELECT * FROM records WHERE id = ?", (rid,)).fetchone()
    if not rec:
        abort(404, "Record not found")

    real_owner = db.execute("SELECT id, username FROM users WHERE id = ?", (rec["user_id"],)).fetchone()
    if not real_owner:
        abort(404, "Record owner not found")

    profile = db.execute(
        "SELECT first_name, last_name, program, year FROM profiles WHERE user_id = ?",
        (real_owner["id"],)
    ).fetchone()

    student_name = f"{profile['first_name']} {profile['last_name']}".strip() if profile else "—"
    student_program = profile['program'] if profile and profile['program'] else "—"
    student_year = profile['year'] if profile and profile['year'] else "—"

    supplied_user = db.execute("SELECT id, username FROM users WHERE username = ?", (decoded_username,)).fetchone()

    if b64user != ADMIN_B64:
        if not supplied_user or supplied_user["id"] != rec["user_id"]:
            abort(403, "Forbidden")

    file_path = os.path.join(app.config["UPLOADS_DIR"], rec["file_path"])
    if not os.path.exists(file_path):
        abort(404, "File not found")

    with open(file_path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        rows = list(reader)

    header_lines = []
    table_rows = []
    found_table = False
    for row in rows:
        if len(row) >= 1 and row[0].strip().lower().startswith("course"):
            found_table = True
            table_rows.append(row)
        elif found_table:
            table_rows.append(row)
        else:
            header_lines.append(row)

    flag_lines = [r[0] for r in rows if r and any("FLAG" in c for c in r)]

    return render_template(
        "record_view.html",
        record=rec,
        header_lines=header_lines,
        table_rows=table_rows,
        flag_lines=flag_lines,
        owner=real_owner,
        student_name=student_name,
        student_program=student_program,
        student_year=student_year
    )

# -----------------------
# Registration / Login
# -----------------------
@app.route("/register", methods=("GET","POST"))
def register():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        email = request.form.get("email","").strip()
        password = request.form.get("password","")
        if not username or not password:
            flash("username and password required")
            return render_template("register.html")
        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (username,email,password_hash,role) VALUES (?,?,?,?)",
                (username, email, hash_password(password), "student")
            )
            db.commit()
            flash("Account created. Please login.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username already exists")
            return render_template("register.html")
    return render_template("register.html")

@app.route("/login", methods=("GET","POST"))
@limiter.limit("20 per minute")
def login():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","")
        db = get_db()
        row = db.execute(
            "SELECT * FROM users WHERE username = ? AND password_hash = ? AND role = 'student'",
            (username, hash_password(password))
        ).fetchone()
        if row:
            session['user_id'] = row['id']
            p = db.execute("SELECT * FROM profiles WHERE user_id = ?", (row['id'],)).fetchone()
            if not p:
                return redirect(url_for("onboard"))
            return redirect(url_for("dashboard"))
        flash("Invalid credentials (DB: SQLite)")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/reset-request", endpoint="reset_request")
def reset_request():
    return "<h3>Password reset not available yet.</h3><p><a href='/login'>Back to login</a></p>"

# -----------------------
# Add/edit records
# -----------------------
@app.route("/records/add", methods=("GET", "POST"))
@login_required
def add_record():
    user = current_user()
    db = get_db()

    count = db.execute("SELECT COUNT(*) FROM records WHERE user_id = ?", (user["id"],)).fetchone()[0]
    if count >= 5:
        flash("You can only have up to 5 transcripts.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        year_raw = request.form.get("year", "").strip()
        codes = request.form.getlist("course_code[]")
        names = request.form.getlist("course_name[]")
        credits_list = request.form.getlist("credits[]")
        grades = request.form.getlist("grade[]")

        courses = []
        for code, name, cr, gr in zip(codes, names, credits_list, grades):
            code = code.strip()
            name = name.strip()
            gr = gr.strip()
            cr = cr.strip()
            if not (code or name or cr or gr):
                continue
            if not (code and name and cr and gr):
                flash("All course fields must be filled for each row.", "error")
                return redirect(url_for("add_record"))
            try:
                cr_int = int(cr)
            except ValueError:
                flash("Credits must be numeric.", "error")
                return redirect(url_for("add_record"))
            courses.append((code, name, cr_int, gr))

        if len(courses) > 10:
            flash("A transcript cannot have more than 10 courses.", "error")
            return redirect(request.path)

        if not courses:
            flash("You must add at least one course.", "error")
            return redirect(url_for("add_record"))

        try:
            year = int(year_raw)
        except ValueError:
            flash("Year must be numeric.", "error")
            return redirect(url_for("add_record"))

        uid = user["id"]
        uname = user["username"]
        rand = secrets.token_hex(2)
        filename = f"{uname}-A{uid}-{year}-{rand}.csv"
        rel_path = os.path.join("transcripts", filename)
        abs_dir = os.path.join(app.config["UPLOADS_DIR"], "transcripts")
        os.makedirs(abs_dir, exist_ok=True)
        abs_path = os.path.join(abs_dir, filename)

        with open(abs_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Student", uname])
            w.writerow(["Year", year])
            w.writerow([])
            w.writerow(["Course Code", "Course Name", "Credits", "Grade"])
            for code, name, cr_int, gr in courses:
                w.writerow([code, name, cr_int, gr])

        db.execute(
            "INSERT INTO records (user_id, file_path, year, type, visibility) VALUES (?, ?, ?, ?, ?)",
            (uid, rel_path, year, "transcript", "private")
        )
        db.commit()
        rid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

        b64 = base64.b64encode(uname.encode()).decode()
        flash("Record created successfully.", "success")
        return redirect(url_for("view_record", b64user=b64, rid=rid))

    return render_template("record_add.html")

# -----------------------
# Onboarding & Dashboard
# -----------------------
@app.route("/onboard", methods=("GET", "POST"))
@login_required
def onboard():
    user = current_user()
    db = get_db()
    if request.method == "POST":
        data = {
            "first_name": request.form.get("first_name", "").strip(),
            "last_name": request.form.get("last_name", "").strip(),
            "dob": request.form.get("dob", "").strip(),
            "gender": request.form.get("gender", "").strip(),
            "program": request.form.get("program", "").strip(),
            "year": request.form.get("year", "").strip(),
            "phone": request.form.get("phone", "").strip(),
            "address": request.form.get("address", "").strip(),
            "city": request.form.get("city", "").strip(),
            "country": request.form.get("country", "").strip(),
            "previous_school": request.form.get("previous_school", "").strip(),
            "qualification": request.form.get("qualification", "").strip(),
            "gpa": request.form.get("gpa", "").strip(),
            "emergency_name": request.form.get("emergency_name", "").strip(),
            "emergency_relation": request.form.get("emergency_relation", "").strip(),
            "emergency_phone": request.form.get("emergency_phone", "").strip()
        }
        db.execute("DELETE FROM profiles WHERE user_id = ?", (user["id"],))
        db.execute("""
            INSERT INTO profiles (
                user_id, first_name, last_name, dob, gender, program, year,
                phone, address, city, country,
                previous_school, qualification, gpa,
                emergency_name, emergency_relation, emergency_phone
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user["id"],
            data["first_name"], data["last_name"], data["dob"], data["gender"],
            data["program"], data["year"],
            data["phone"], data["address"], data["city"], data["country"],
            data["previous_school"], data["qualification"], data["gpa"],
            data["emergency_name"], data["emergency_relation"], data["emergency_phone"]
        ))
        db.commit()
        flash("Profile information saved successfully.", "success")
        return redirect(url_for("dashboard"))
    return render_template("onboard.html")

@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    db = get_db()
    profile = db.execute("SELECT * FROM profiles WHERE user_id = ?", (user["id"],)).fetchone()
    records = db.execute(
        "SELECT id, file_path, year, type, visibility FROM records WHERE user_id = ? ORDER BY year DESC",
        (user["id"],)
    ).fetchall()
    b64 = base64.b64encode(user['username'].encode()).decode()
    return render_template("dashboard.html", user=user, profile=profile, records=records, b64=b64)

@app.route("/records/<int:rid>/edit", methods=("GET", "POST"))
@login_required
def edit_record(rid):
    user = current_user()
    db = get_db()

    rec = db.execute("SELECT * FROM records WHERE id = ?", (rid,)).fetchone()
    if not rec:
        abort(404, "Record not found")

    # only owner can edit
    if rec["user_id"] != user["id"]:
        abort(403, "Forbidden")

    abs_path = os.path.join(UPLOADS_DIR, rec["file_path"])
    if not os.path.exists(abs_path):
        abort(404, "File not found")

    if request.method == "POST":
        year_raw = request.form.get("year", "").strip()
        visibility = "private"

        codes = request.form.getlist("course_code[]")
        names = request.form.getlist("course_name[]")
        credits_list = request.form.getlist("credits[]")
        grades = request.form.getlist("grade[]")

        courses = []
        for code, name, cr, gr in zip(codes, names, credits_list, grades):
            code = code.strip()
            name = name.strip()
            gr = gr.strip()
            cr = cr.strip()
            if not (code or name or cr or gr):
                continue
            if not (code and name and cr and gr):
                flash("All course fields must be filled for each row.", "error")
                return redirect(url_for("edit_record", rid=rid))
            try:
                cr_int = int(cr)
            except ValueError:
                flash("Credits must be numeric.", "error")
                return redirect(url_for("edit_record", rid=rid))
            courses.append((code, name, cr_int, gr))

        # limit: maximum 10 courses per transcript
        if len(courses) > 10:
            flash("A transcript cannot have more than 10 courses.", "error")
            return redirect(request.path)

        if not courses:
            flash("You must keep at least one course.", "error")
            return redirect(url_for("edit_record", rid=rid))

        try:
            year = int(year_raw)
        except ValueError:
            flash("Year must be numeric.", "error")
            return redirect(url_for("edit_record", rid=rid))

        # rewrite CSV
        with open(abs_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Student", user["username"]])
            w.writerow(["Year", year])
            w.writerow([])
            w.writerow(["Course Code", "Course Name", "Credits", "Grade"])
            for code, name, cr_int, gr in courses:
                w.writerow([code, name, cr_int, gr])

        # update metadata in DB
        db.execute(
            "UPDATE records SET year = ?, visibility = ? WHERE id = ?",
            (year, visibility, rid)
        )
        db.commit()

        b64 = base64.b64encode(user["username"].encode()).decode()
        flash("Record updated successfully.", "success")
        return redirect(url_for("view_record", b64user=b64, rid=rid))

    # GET: parse existing CSV to prefill form
    rows = []
    with open(abs_path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        rows = list(reader)

    # grab year from DB (canonical)
    year = rec["year"]
    courses = []
    in_table = False
    for row in rows:
        if not row:
            continue
        if not in_table and row[0].strip().lower().startswith("course code"):
            in_table = True
            continue
        if in_table:
            if len(row) < 4:
                continue
            code, name, cr, gr = row[0], row[1], row[2], row[3]
            if code.strip():
                courses.append((code, name, cr, gr))

    return render_template(
        "record_edit.html",
        record=rec,
        year=year,
        visibility=rec["visibility"],
        courses=courses
    )
# -----------------------
# Admin routes (intentional CTF vuln: SQLi)
# -----------------------
def allowed_admin_ua():
    ua = request.headers.get("User-Agent","")
    return ROBOTS_UA_TOKEN in ua

from functools import wraps

def get_user_by_id(uid):
    if not uid:
        return None
    db = get_db()
    return db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

def admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not allowed_admin_ua():
            abort(404)
        uid = session.get("user_id")
        if not uid:
            return redirect(url_for("admin"))
        user = get_user_by_id(uid)
        if not user or user["role"] != "admin":
            abort(403)
        return f(*args, **kwargs)
    return wrapped

@app.route("/admin", methods=("GET", "POST"))
def admin():
    if not allowed_admin_ua():
         abort(404)

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        db = get_db()
        vuln_sql = f"SELECT * FROM users WHERE username = '{username}' AND password_hash = '{hash_password(password)}' AND role = 'admin';"
        try:
            row = db.execute(vuln_sql).fetchone()
        except Exception:
            row = None
        if row:
            session['user_id'] = row['id']
            return redirect(url_for("admin_dashboard"))
        else:
            flash("Invalid admin credentials")
    return render_template("admin_login.html")

@app.route("/admin/dashboard")
def admin_dashboard():
    if not allowed_admin_ua():
         abort(404)
    user = current_user()
    return render_template("admin_dashboard.html", user=user)

def seed_admin_tables():
    db = get_db()
    try:
        db.execute("CREATE TABLE IF NOT EXISTS admin_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, note TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS admin_flags (id INTEGER PRIMARY KEY AUTOINCREMENT, flag TEXT)")
        c = db.execute("SELECT COUNT(*) AS c FROM admin_flags").fetchone()["c"]
        if c == 0:
            val = "CCUBED_CTF{SQL!_INJ3CT10N_select*9aB!}"
            db.execute("INSERT INTO admin_flags (flag) VALUES (?)", (val,))
        c2 = db.execute("SELECT COUNT(*) AS c FROM admin_notes").fetchone()["c"]
        if c2 == 0:
            db.execute("INSERT INTO admin_notes (note) VALUES (?)", ("Registry: maintenance scheduled",))
        db.commit()
    except Exception:
        pass

with app.app_context():
    seed_admin_tables()

@app.route("/admin/search", methods=("GET","POST"))
@admin_required
def admin_search():
    if not allowed_admin_ua():
         abort(404)
    db = get_db()
    results = []
    if request.method == "POST":
        q = request.form.get("q", "")
        sql = f"SELECT id, note FROM admin_notes WHERE note LIKE '%{q}%'"
        try:
            results = db.execute(sql).fetchall()
        except Exception as e:
            flash(f"DB Error: {e}", "error")
    return render_template("admin_search.html", results=results)

# -----------------------
# Supporting documents (weak access checks are intentional)
# -----------------------
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTS

@app.route("/upload/supporting", methods=("GET", "POST"))
@login_required
def upload_supporting():
    if request.method == "POST":
        f = request.files.get("file")
        if not f or f.filename == "":
            flash("No file selected.", "error")
            return redirect(request.url)
        if not allowed_file(f.filename):
            flash("Invalid file type. Only CSV, PDF, DOCX, PNG, JPG allowed.", "error")
            return redirect(request.url)
        filename = secure_filename(f.filename)
        save_path = os.path.join(SUPPORT_DIR, filename)
        f.save(save_path)
        flash("File uploaded successfully.", "success")
        return redirect(url_for("list_supporting"))
    return render_template("upload_supporting.html")

@app.route("/supportingdocuments")
@login_required
def list_supporting():
    files = os.listdir(SUPPORT_DIR)
    return render_template("list_supporting.html", files=files)

@app.route("/supportingdocuments/<path:fname>")
def get_support_file(fname):
    raw_uri = request.environ.get("RAW_URI") or request.environ.get("REQUEST_URI") or ""
    logger.info("get_support_file: fname(decoded by Flask)=%s, raw_uri=%s, request.full_path=%s",
                fname, raw_uri, request.full_path)

    encoded_segment = None
    if raw_uri:
        m = re.search(r"/supportingdocuments/([^?]*)", raw_uri, re.IGNORECASE)
        if m:
            encoded_segment = m.group(1)

    if encoded_segment and ("%2e" in encoded_segment.lower() or "%2f" in encoded_segment.lower()):
        decoded = unquote(encoded_segment)
        logger.info("Using encoded_segment -> decoded=%s", decoded)
    else:
        decoded = fname
        logger.info("Using Flask-decoded fname -> %s", decoded)

    if os.path.isabs(decoded) or "\x00" in decoded:
        logger.warning("Rejected absolute path or null byte: %s", decoded)
        return CHEEKY_MSG, 403

    decoded = decoded.replace("\\", "/")
    parts = PurePosixPath(decoded).parts
    up_count = sum(1 for p in parts if p == "..")
    if up_count > 2:
        logger.warning("Rejected: too many upward traversals (%d > 2) for decoded=%s", up_count, decoded)
        return CHEEKY_MSG, 403

    base = Path(SUPPORT_DIR).resolve()
    try:
        allowed_base = base.parents[1]
    except IndexError:
        allowed_base = Path(base.root)

    candidate = (base.joinpath(*parts)).resolve()

    try:
        candidate.relative_to(allowed_base)
    except Exception:
        return CHEEKY_MSG, 403

    if candidate.is_dir():
        return CHEEKY_MSG, 403

    if not candidate.exists() or not candidate.is_file():
        return CHEEKY_MSG, 404

    return send_file(str(candidate), as_attachment=True)

# -----------------------
# Run
# -----------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=7000, debug=True)

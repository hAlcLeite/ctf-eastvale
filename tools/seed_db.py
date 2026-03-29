#!/usr/bin/env python3
"""
Seed script for UniRecords-CTF
Creates a fresh SQLite database with an admin and 100 dummy student users.
"""

import os, sys, sqlite3, hashlib, random, secrets,csv
sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from config import DB_PATH, UPLOADS_DIR

# ================================================================
# SETUP
# ================================================================
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()

# connect
conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# ================================================================
# TABLES
# ================================================================
cur.executescript("""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE,
    email TEXT,
    password_hash TEXT,
    role TEXT DEFAULT 'student'
);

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

CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    file_path TEXT,
    year INTEGER,
    type TEXT,
    visibility TEXT DEFAULT 'private'
);
""")
conn.commit()

# ================================================================
# SAMPLE DATA POOLS
# ================================================================
FIRST_NAMES = [
    "John", "Mary", "Alex", "Sarah", "Michael", "Emma", "Liam", "Sophia",
    "Daniel", "Olivia", "Ethan", "Isabella", "Jacob", "Ava", "Noah", "Mia",
    "Lucas", "Charlotte", "Henry", "Amelia"
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Rodriguez", "Martinez", "Wilson", "Anderson", "Taylor",
    "Thomas", "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson"
]
PROGRAMS = [
    "B.Sc. Computer Systems Engineering",
    "B.Eng. Electrical & Computer Engineering",
    "B.A. Economics",
    "B.Sc. Computer Science",
    "B.A. Psychology",
    "B.Com. Accounting",
    "M.Sc. Data Analytics",
    "M.Eng. Software Engineering",
    "B.Sc. Physics",
    "B.Sc. Biology"
]
CITIES = ["Ottawa", "Toronto", "Montreal", "Vancouver", "Calgary", "Edmonton", "Halifax"]
COUNTRIES = ["Canada", "USA", "UK", "India", "Nigeria", "Germany"]
SCHOOLS = ["Central High School", "Westview Academy", "Maple Collegiate", "Northview High", "Riverside Institute"]

# ================================================================
# INSERT ADMIN USER
# ================================================================
try:
    cur.execute("INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, ?)",
                ("admin", "admin@eastvale.edu", hash_pw("adminpass"), "admin"))
    print("Admin inserted (admin / adminpass)")
except sqlite3.IntegrityError:
    print("⚠️ Admin already exists, skipping")

conn.commit()

# ================================================================
# GENERATE 100 DUMMY USERS
# ================================================================
def random_name():
    return random.choice(FIRST_NAMES), random.choice(LAST_NAMES)

for i in range(1, 101):
    first, last = random_name()
    username = f"{first.lower()}{i}"
    email = f"{username}@student.eastvale.edu"
    password = secrets.token_hex(3)  # short hex password like 'a9b2f4'
    hashed = hash_pw(password)

    try:
        cur.execute("INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    (username, email, hashed, "student"))
        uid = cur.lastrowid

        dob = f"{random.randint(1998,2006)}-{random.randint(1,12):02d}-{random.randint(1,28):02d}"
        gender = random.choice(["Male", "Female", "Non-binary"])
        program = random.choice(PROGRAMS)
        year = random.randint(2024, 2028)
        phone = f"+1 (613) 555-{random.randint(1000,9999)}"
        address = f"{random.randint(10,999)} {random.choice(['King','Queen','Maple','Main','Elm'])} St."
        city = random.choice(CITIES)
        country = random.choice(COUNTRIES)
        prev_school = random.choice(SCHOOLS)
        qualification = "High School Diploma"
        gpa = f"{round(random.uniform(3.0,4.0),2)} / 4.0"
        emergency_name = random.choice(FIRST_NAMES) + " " + random.choice(LAST_NAMES)
        emergency_relation = random.choice(["Mother", "Father", "Guardian"])
        emergency_phone = f"+1 (613) 555-{random.randint(1000,9999)}"

        cur.execute("""
            INSERT INTO profiles (
                user_id, first_name, last_name, dob, gender, program, year,
                phone, address, city, country, previous_school, qualification,
                gpa, emergency_name, emergency_relation, emergency_phone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            uid, first, last, dob, gender, program, year,
            phone, address, city, country, prev_school, qualification,
            gpa, emergency_name, emergency_relation, emergency_phone
        ))

        # Create 2 transcript files per user
               # ============================================================
        # Create 2 transcript CSV files per user (year-1, year)
        # ============================================================
        courses = [
            ("ENG101", "English Composition", 3),
            ("MAT101", "Calculus I", 3),
            ("PHY101", "Physics I", 4),
            ("CSC110", "Intro to Programming", 3),
            ("CSC210", "Data Structures", 3),
            ("ECO101", "Microeconomics", 3),
            ("HIS100", "World History", 3),
            ("PSY110", "Intro to Psychology", 3)
        ]
        grade_points = {"A+":4.0,"A":4.0,"A-":3.7,"B+":3.3,"B":3.0,"B-":2.7,"C+":2.3,"C":2.0,"C-":1.7,"D":1.0,"F":0.0}
        grade_choices = list(grade_points.keys())

        for yr in [year - 1, year]:
            # File name exactly as before, but with .csv
            filename = f"{username}-A{uid}-{yr}.csv"
            rel_path = os.path.join("transcripts", filename)
            abs_dir = os.path.join(UPLOADS_DIR, "transcripts")
            os.makedirs(abs_dir, exist_ok=True)
            abs_path = os.path.join(abs_dir, filename)

            # Write transcript CSV
            total_credits, total_points = 0, 0
            with open(abs_path, "w", newline='', encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Student", f"{first} {last}"])
                writer.writerow(["Program", program])
                writer.writerow(["Admission Year", year])
                writer.writerow([])
                writer.writerow(["Course Code", "Course Name", "Credits", "Grade", "Grade Points"])

                for course_code, course_name, credits in random.sample(courses, k=random.randint(5,8)):
                    grade = random.choice(grade_choices)
                    pts = grade_points[grade]
                    total_credits += credits
                    total_points += pts * credits
                    writer.writerow([course_code, course_name, credits, grade, pts])

                gpa = round(total_points / total_credits, 2)
                writer.writerow([])
                writer.writerow(["Total Credits", total_credits])
                writer.writerow(["Cumulative GPA", gpa])

            # Insert record into DB with *relative* path for app display
            cur.execute(
                "INSERT INTO records (user_id, file_path, year, type, visibility) VALUES (?, ?, ?, ?, ?)",
                (uid, rel_path, yr, "transcript", "private")
            )


        print(f" Created {username} / {password}")

    except sqlite3.IntegrityError:
        print(f"⚠️Skipped {username} (already exists)")

conn.commit()
conn.close()

print("\n Database seeded successfully with 1 admin and 100 students.")
print(" Location:", DB_PATH)
print(" Uploads folder:", UPLOADS_DIR)

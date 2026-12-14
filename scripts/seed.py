"""Destructively seed a disposable development database with demo curriculum and records."""
from werkzeug.security import generate_password_hash
from dotenv import load_dotenv
load_dotenv()
from config import Config
from models.database import get_db
from services.demo_accounts import DEMO_PASSWORD, STUDENTS
from services.demo_data import build_seed_enrollment_records
from services.deployment_initializer import backup_existing_database

SUBJECTS = [
    ('LN01_CC101', 'Introduction to Computing', 3, 1, 1, 'IT', []),
    ('LN01_CC102', 'Computer Programming 1', 3, 1, 1, 'IT', []),
    ('LN01_CC103', 'Computer Fundamentals', 3, 1, 1, 'IT', []),
    ('LN01_CC104', 'Purposive Communication', 3, 1, 1, 'General Education', []),
    ('LN01_CC105', 'Mathematics in the Modern World', 3, 1, 1, 'General Education', []),
    ('LN01_CC201', 'Computer Programming 2', 3, 1, 2, 'IT', ['LN01_CC102']),
    ('LN01_CC202', 'Data Structures', 3, 1, 2, 'IT', ['LN01_CC102']),
    ('LN01_CC203', 'Object-Oriented Programming', 3, 1, 2, 'IT', ['LN01_CC103']),
    ('LN01_CC204', 'Science, Technology and Society', 3, 1, 2, 'General Education', []),
    ('LN01_CC205', 'Ethics', 3, 1, 2, 'General Education', []),
    ('LN01_CC301', 'Database Management Systems 1', 3, 2, 1, 'IT', ['LN01_CC201']),
    ('LN01_CC302', 'Web Development 1', 3, 2, 1, 'IT', ['LN01_CC201']),
    ('LN01_CC303', 'Computer Organization', 3, 2, 1, 'IT', ['LN01_CC203']),
    ('LN01_CC304', 'Understanding the Self', 3, 2, 1, 'General Education', []),
    ('LN01_CC305', 'Readings in Philippine History', 3, 2, 1, 'General Education', []),
    ('LN01_CC401', 'Database Management Systems 2', 3, 2, 2, 'IT', ['LN01_CC301']),
    ('LN01_CC402', 'Web Development 2', 3, 2, 2, 'IT', ['LN01_CC302']),
    ('LN01_CC403', 'Systems Analysis and Design', 3, 2, 2, 'IT', ['LN01_CC301']),
    ('LN01_CC404', 'The Contemporary World', 3, 2, 2, 'General Education', []),
    ('LN01_CC405', 'Art Appreciation', 3, 2, 2, 'General Education', []),
    ('LN01_CC501', 'Advanced Database Systems', 3, 3, 1, 'IT', ['LN01_CC401']),
    ('LN01_CC502', 'Mobile Application Development', 3, 3, 1, 'IT', ['LN01_CC402']),
    ('LN01_CC503', 'Software Engineering', 3, 3, 1, 'IT', ['LN01_CC403']),
    ('LN01_CC504', 'Technology and Society', 3, 3, 1, 'General Education', []),
    ('LN01_CC505', 'Entrepreneurship', 3, 3, 1, 'General Education', []),
    ('LN01_CC601', 'Cloud Computing Fundamentals', 3, 3, 2, 'IT', ['LN01_CC501']),
    ('LN01_CC602', 'Network Administration', 3, 3, 2, 'IT', ['LN01_CC503']),
    ('LN01_CC603', 'Information Assurance and Security', 3, 3, 2, 'IT', ['LN01_CC503']),
    ('LN01_CC604', 'Environmental Science', 3, 3, 2, 'General Education', []),
    ('LN01_CC605', 'Life and Works of Rizal', 3, 3, 2, 'General Education', []),
    ('LN01_CC701', 'Capstone Project 1', 3, 4, 1, 'IT', ['LN01_CC503']),
    ('LN01_CC702', 'IT Project Management', 3, 4, 1, 'IT', ['LN01_CC503']),
    ('LN01_CC703', 'Systems Integration', 3, 4, 1, 'IT', ['LN01_CC601']),
    ('LN01_CC704', 'Professional Ethics', 3, 4, 1, 'General Education', []),
    ('LN01_CC705', 'Technical Writing', 3, 4, 1, 'General Education', []),
    ('LN01_CC801', 'Capstone Project 2', 3, 4, 2, 'IT', ['LN01_CC701']),
    ('LN01_CC802', 'IT Practicum', 3, 4, 2, 'IT', ['LN01_CC702']),
    ('LN01_CC803', 'Emerging Technologies', 3, 4, 2, 'IT', ['LN01_CC703']),
    ('LN01_CC804', 'Contemporary World Issues', 3, 4, 2, 'General Education', []),
    ('LN01_CC805', 'Career Development', 3, 4, 2, 'General Education', []),
]

def backup_database():
    backup_path = backup_existing_database(Config.DATABASE_PATH)
    if backup_path:
        print(f"Database backup created: {backup_path}")

def create_seed_app():
    backup_database()
    from app import create_app
    return create_app()

app = create_seed_app()
with app.app_context():
    db = get_db()
    # Refresh curriculum and sample enrollments while retaining non-demo accounts.
    db.execute("DELETE FROM eligibility_results")
    db.execute("DELETE FROM enrollments")
    db.execute("DELETE FROM prerequisites")
    db.execute("DELETE FROM subjects")

    for code, title, units, year, semester, category, _ in SUBJECTS:
        db.execute("INSERT INTO subjects(subject_code,title,units,year_level,semester,description) VALUES(?,?,?,?,?,?)",
                   (code, title, units, year, semester, category))
    for code, _title, _units, _year, _semester, _category, prerequisites in SUBJECTS:
        for prerequisite in prerequisites:
            db.execute("INSERT INTO prerequisites(subject_code,prerequisite_code) VALUES(?,?)", (code, prerequisite))

    # Remove only older generated demo accounts beyond the requested 10 students and one staff account per role.
    for role, keep in (("student", 10), ("adviser", 1), ("chair", 1)):
        extras = db.execute("SELECT id, username, student_id FROM users WHERE role=? AND username LIKE ? AND email LIKE '%@example.test'",
                            (role, f"{role}%")).fetchall()
        for user in extras:
            suffix = user["username"].replace(role, "")
            try: number = int(suffix)
            except ValueError: continue
            if number > keep:
                if role == "student" and user["student_id"]:
                    db.execute("DELETE FROM students WHERE student_id=?", (user["student_id"],))
                db.execute("DELETE FROM users WHERE id=?", (user["id"],))

    # Create/update 10 student accounts and linked profiles with correct year levels.
    for index, (year, student_id, full_name) in enumerate(STUDENTS, 1):
        username = f"student{index:02d}"
        email = f"{username}@example.test"
        existing = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if existing:
            user_id = existing["id"]
            db.execute("UPDATE users SET password_hash=?, role='student', full_name=?, email=?, student_id=? WHERE id=?",
                       (generate_password_hash(DEMO_PASSWORD), full_name, email, student_id, user_id))
        else:
            cur = db.execute("INSERT INTO users(username,password_hash,role,full_name,email,student_id) VALUES(?,?,?,?,?,?)",
                             (username, generate_password_hash(DEMO_PASSWORD), "student", full_name, email, student_id))
            user_id = cur.lastrowid
        db.execute("INSERT INTO students(student_id,user_id,full_name,year_level) VALUES(?,?,?,?) "
                   "ON CONFLICT(student_id) DO UPDATE SET user_id=excluded.user_id, full_name=excluded.full_name, year_level=excluded.year_level",
                   (student_id, user_id, full_name, year))

    # Ensure one working demo account for each staff role.
    for role, full_name in (("adviser", "Demo Academic Adviser"), ("chair", "Demo Program Chair")):
        username = f"{role}01"; email = f"{username}@example.test"
        existing = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if existing:
            db.execute("UPDATE users SET password_hash=?, role=?, full_name=?, email=?, student_id=NULL WHERE id=?",
                       (generate_password_hash(DEMO_PASSWORD), role, full_name, email, existing["id"]))
        else:
            db.execute("INSERT INTO users(username,password_hash,role,full_name,email) VALUES(?,?,?,?,?)",
                       (username, generate_password_hash(DEMO_PASSWORD), role, full_name, email))

    # Keep manual seed scenarios in sync with the non-destructive initializer.
    seed_subjects = [
        {"subject_code": item[0], "year_level": item[3], "semester": item[4]}
        for item in SUBJECTS
    ]
    for row in build_seed_enrollment_records(seed_subjects, STUDENTS):
        db.execute(
            "INSERT INTO enrollments(student_id,subject_code,status,grade,term) "
            "VALUES(?,?,?,?,?)",
            (
                row["student_id"],
                row["subject_code"],
                row["status"],
                row["grade"],
                row["term"],
            ),
        )

    db.commit()
    print("CurricTrack eight-semester demo data refreshed successfully.")
    print(f"Subjects: {len(SUBJECTS)} (40 across 8 semesters)")
    print(f"Students: {len(STUDENTS)} (10 total across Years 1-4)")
    print("Staff demo accounts: adviser01, chair01")

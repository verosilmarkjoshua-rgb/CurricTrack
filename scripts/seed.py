"""Seed CurricTrack with a four-year/eight-semester sample curriculum and 10 demo students.

The sample academic records are fictional. Existing SQLite databases are backed up before
refreshing the demo curriculum and demo student academic records.
"""
from datetime import datetime
from pathlib import Path
import shutil
from werkzeug.security import generate_password_hash
from app import create_app
from config import Config
from models.database import get_db

DEMO_PASSWORD = "DemoPass123!"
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

# Two Year 1 students, three Year 2, two Year 3, and three Year 4 students.
STUDENTS = [
    (1, "26-LN-0001", "Alex Rivera"),
    (1, "26-LN-0002", "Jamie Santos"),
    (2, "26-LN-0003", "Taylor Reyes"),
    (2, "26-LN-0004", "Morgan Cruz"),
    (2, "26-LN-0005", "Casey Garcia"),
    (3, "26-LN-0006", "Jordan Mendoza"),
    (3, "26-LN-0007", "Riley Flores"),
    (4, "26-LN-0008", "Avery Castillo"),
    (4, "26-LN-0009", "Quinn Dela Cruz"),
    (4, "26-LN-0010", "Cameron Lim"),
]

def backup_database():
    db_path = Path(Config.DATABASE_PATH)
    if db_path.exists() and db_path.stat().st_size:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_path = db_path.with_name(f"{db_path.stem}-backup-{stamp}{db_path.suffix}")
        shutil.copy2(db_path, backup_path)
        print(f"Database backup created: {backup_path}")

backup_database()
app = create_app()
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

    # Students have records for every semester before their current year/semester.
    # Failures are represented by grades above 3.00; they are never counted as completed.
    all_terms = {(y, s): [item for item in SUBJECTS if item[3] == y and item[4] == s] for y in range(1, 5) for s in (1, 2)}
    failure_map = {
        "26-LN-0004": {"LN01_CC102"},
        # student05 and student06 have their two current-term failures below.
        "26-LN-0007": {"LN01_CC301"},
        "26-LN-0009": {"LN01_CC401", "LN01_CC503"},
    }
    for index, (year_level, student_id, _name) in enumerate(STUDENTS, 1):
        # Year 1 accounts are starting in first semester; upper years have complete prior-term histories.
        for y in range(1, year_level):
            for semester in (1, 2):
                # Only include terms strictly before the student's current academic year.
                for subject in all_terms[(y, semester)]:
                    code = subject[0]
                    grade = 5.00 if code in failure_map.get(student_id, set()) else [1.75, 2.00, 2.25, 2.50, 3.00][(index + len(code)) % 5]
                    term_label = f"SY2025-2026-Y{y}-S{semester}"
                    status = "failed" if grade > 3.00 else "completed"
                    db.execute("INSERT INTO enrollments(student_id,subject_code,status,grade,term) VALUES(?,?,?,?,?)",
                               (student_id, code, status, grade, term_label))

    # Featured Year 2 irregular-student scenario: student05 is at the end of
    # Year 2, Semester 1. They failed IT301 and IT302, prerequisites for three
    # Year 2, Semester 2 IT subjects. Other subjects in the term were passed.
    year2_student = "26-LN-0005"
    for subject in all_terms[(2, 1)]:
        code = subject[0]
        grade = 5.00 if code in {"LN01_CC301", "LN01_CC302"} else 2.25
        status = "failed" if grade > 3.00 else "completed"
        db.execute("INSERT INTO enrollments(student_id,subject_code,status,grade,term) VALUES(?,?,?,?,?)",
                   (year2_student, code, status, grade, "SY2025-2026-Y2-S1"))

    # Featured Year 3 irregular-student scenario: Jordan Mendoza (student06) is
    # at the end of Year 3, Semester 1. They failed IT501 and IT503. This blocks
    # IT601, IT602, and IT603 in Year 3, Semester 2 until both are passed on retake.
    year3_student = "26-LN-0006"
    for subject in all_terms[(3, 1)]:
        code = subject[0]
        grade = 5.00 if code in {"LN01_CC501", "LN01_CC503"} else 2.25
        status = "failed" if grade > 3.00 else "completed"
        db.execute("INSERT INTO enrollments(student_id,subject_code,status,grade,term) VALUES(?,?,?,?,?)",
                   (year3_student, code, status, grade, "SY2025-2026-Y3-S1"))

    db.commit()
    print("CurricTrack eight-semester demo data refreshed successfully.")
    print(f"Subjects: {len(SUBJECTS)} (40 across 8 semesters)")
    print(f"Students: {len(STUDENTS)} (10 total across Years 1-4)")
    print("Staff demo accounts: adviser01, chair01")
    print(f"Demo password: {DEMO_PASSWORD}")

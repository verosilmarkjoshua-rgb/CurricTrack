from werkzeug.security import generate_password_hash


DEMO_PASSWORD = "DemoPass123!"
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
STAFF = (
    ("adviser01", "adviser", "Demo Academic Adviser"),
    ("chair01", "chair", "Demo Program Chair"),
)


def ensure_demo_accounts(db):
    result = {
        "accounts": {"inserted": 0, "skipped": 0, "rejected": 0},
        "profiles": {"inserted": 0, "skipped": 0, "rejected": 0},
    }

    db.execute("BEGIN IMMEDIATE")
    try:
        for index, (year_level, student_id, full_name) in enumerate(STUDENTS, 1):
            username = f"student{index:02d}"
            email = f"{username}@example.test"
            user = db.execute(
                "SELECT id, role, student_id FROM users WHERE username=?",
                (username,),
            ).fetchone()
            if user is None:
                cursor = db.execute(
                    "INSERT INTO users(username,password_hash,role,full_name,email,student_id) "
                    "VALUES(?,?,?,?,?,?)",
                    (
                        username,
                        generate_password_hash(DEMO_PASSWORD),
                        "student",
                        full_name,
                        email,
                        student_id,
                    ),
                )
                profile_user_id = cursor.lastrowid
                result["accounts"]["inserted"] += 1
            else:
                profile_user_id = None
                result["accounts"]["skipped"] += 1
                if user["role"] == "student" and user["student_id"] == student_id:
                    linked_profile = db.execute(
                        "SELECT student_id FROM students WHERE user_id=?",
                        (user["id"],),
                    ).fetchone()
                    if linked_profile is None:
                        profile_user_id = user["id"]

            profile = db.execute(
                "SELECT 1 FROM students WHERE student_id=?",
                (student_id,),
            ).fetchone()
            if profile is None:
                db.execute(
                    "INSERT INTO students(student_id,user_id,full_name,year_level) "
                    "VALUES(?,?,?,?)",
                    (student_id, profile_user_id, full_name, year_level),
                )
                result["profiles"]["inserted"] += 1
            else:
                result["profiles"]["skipped"] += 1

        for username, role, full_name in STAFF:
            existing = db.execute(
                "SELECT 1 FROM users WHERE username=?",
                (username,),
            ).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO users(username,password_hash,role,full_name,email) "
                    "VALUES(?,?,?,?,?)",
                    (
                        username,
                        generate_password_hash(DEMO_PASSWORD),
                        role,
                        full_name,
                        f"{username}@example.test",
                    ),
                )
                result["accounts"]["inserted"] += 1
            else:
                result["accounts"]["skipped"] += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result

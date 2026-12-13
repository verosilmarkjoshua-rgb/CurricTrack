
from werkzeug.security import generate_password_hash
from models.database import get_db

DEMO_PASSWORD = "DemoPass123!"

def seed_demo_accounts():
    db = get_db()

    accounts = [
        ("student01", "Alex Rivera", "student", "26-LN-0001"),
        ("student02", "Jamie Santos", "student", "26-LN-0002"),
        ("student03", "Taylor Reyes", "student", "26-LN-0003"),
        ("student04", "Morgan Cruz", "student", "26-LN-0004"),
        ("student05", "Casey Garcia", "student", "26-LN-0005"),
        ("student06", "Jordan Mendoza", "student", "26-LN-0006"),
        ("student07", "Riley Flores", "student", "26-LN-0007"),
        ("student08", "Avery Castillo", "student", "26-LN-0008"),
        ("student09", "Quinn Dela Cruz", "student", "26-LN-0009"),
        ("student10", "Cameron Lim", "student", "26-LN-0010"),
        ("adviser01", "Demo Academic Adviser", "adviser", None),
        ("chair01", "Demo Program Chair", "chair", None),
    ]

    for username, name, role, student_id in accounts:
        existing = db.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if existing:
            continue

        email = f"{username}@example.test"

        cursor = db.execute(
            """INSERT INTO users
            (username, password_hash, role, full_name, email, student_id)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (
                username,
                generate_password_hash(DEMO_PASSWORD),
                role,
                name,
                email,
                student_id
            )
        )

        if role == "student":
            db.execute(
                """INSERT OR IGNORE INTO students
                (student_id, user_id, full_name)
                VALUES (?, ?, ?)""",
                (student_id, cursor.lastrowid, name)
            )

    db.commit()

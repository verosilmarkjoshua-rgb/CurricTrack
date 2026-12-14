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
    usernames = [
        *(f"student{index:02d}" for index in range(1, len(STUDENTS) + 1)),
        *(username for username, _, _ in STAFF),
    ]
    existing_usernames = {
        row["username"]
        for row in db.execute(
            "SELECT username FROM users WHERE username IN ({})".format(
                ",".join("?" for _ in usernames)
            ),
            usernames,
        ).fetchall()
    }
    password_hashes = {
        username: generate_password_hash(DEMO_PASSWORD)
        for username in usernames
        if username not in existing_usernames
    }

    with db:
        db.execute("BEGIN IMMEDIATE")
        for index, (year_level, student_id, full_name) in enumerate(STUDENTS, 1):
            username = f"student{index:02d}"
            email = f"{username}@example.test"
            user = db.execute(
                "SELECT id, role, student_id FROM users WHERE username=?",
                (username,),
            ).fetchone()
            if user is None:
                password_hash = password_hashes.get(username)
                if password_hash is None:
                    password_hash = generate_password_hash(DEMO_PASSWORD)
                cursor = db.execute(
                    "INSERT INTO users(username,password_hash,role,full_name,email,student_id) "
                    "VALUES(?,?,?,?,?,?)",
                    (
                        username,
                        password_hash,
                        "student",
                        full_name,
                        email,
                        student_id,
                    ),
                )
                profile_user_id = cursor.lastrowid
            else:
                profile_user_id = None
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

        for username, role, full_name in STAFF:
            existing = db.execute(
                "SELECT 1 FROM users WHERE username=?",
                (username,),
            ).fetchone()
            if existing is None:
                password_hash = password_hashes.get(username)
                if password_hash is None:
                    password_hash = generate_password_hash(DEMO_PASSWORD)
                db.execute(
                    "INSERT INTO users(username,password_hash,role,full_name,email) "
                    "VALUES(?,?,?,?,?)",
                    (
                        username,
                        password_hash,
                        role,
                        full_name,
                        f"{username}@example.test",
                    ),
                )

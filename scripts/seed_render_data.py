
import csv
import random
from pathlib import Path

from werkzeug.security import generate_password_hash
from models.database import get_db


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

DEMO_PASSWORD = "DemoPass123!"

BASE_DIR = Path(__file__).resolve().parent.parent
CURRICULUM_FILE = BASE_DIR / "data" / "raw" / "sample_curriculum.csv"

# Keep demo records fictional. Never use real student data here.
DEMO_STUDENTS = [
    ("26-LN-0001", "Alex Rivera", 1),
    ("26-LN-0002", "Jamie Santos", 1),
    ("26-LN-0003", "Taylor Reyes", 2),
    ("26-LN-0004", "Morgan Cruz", 2),
    ("26-LN-0005", "Casey Garcia", 2),
    ("26-LN-0006", "Jordan Mendoza", 3),
    ("26-LN-0007", "Riley Flores", 3),
    ("26-LN-0008", "Avery Castillo", 4),
    ("26-LN-0009", "Quinn Dela Cruz", 4),
    ("26-LN-0010", "Cameron Lim", 4),
]

DEMO_ACCOUNTS = [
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

PASSING_GRADES = [1.50, 1.75, 2.00, 2.25, 2.50, 2.75]


# --------------------------------------------------
# LOAD CURRICULUM
# --------------------------------------------------

def load_curriculum():
    """Load fictional curriculum subjects from the CSV file."""

    if not CURRICULUM_FILE.exists():
        raise FileNotFoundError(
            f"Curriculum file not found: {CURRICULUM_FILE}"
        )

    with CURRICULUM_FILE.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:
        rows = list(csv.DictReader(file))

    if not rows:
        raise ValueError("The curriculum CSV contains no subjects.")

    required_columns = {
        "subject_code",
        "title",
        "units",
        "year_level",
        "semester",
        "prerequisites",
    }

    missing_columns = required_columns - set(rows[0].keys())

    if missing_columns:
        raise ValueError(
            f"Curriculum CSV is missing columns: {missing_columns}"
        )

    return rows


# --------------------------------------------------
# CREATE DEMO ACCOUNTS
# --------------------------------------------------

def seed_demo_accounts(db):
    """Create fictional student, adviser, and chair accounts."""

    password_hash = generate_password_hash(DEMO_PASSWORD)

    for username, name, role, student_id in DEMO_ACCOUNTS:
        email = f"{username}@example.test"

        cursor = db.execute(
            """
            INSERT INTO users
            (username, password_hash, role, full_name, email, student_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                password_hash,
                role,
                name,
                email,
                student_id,
            ),
        )

        user_id = cursor.lastrowid

        if role == "student":
            student = next(
                item for item in DEMO_STUDENTS
                if item[0] == student_id
            )

            _, student_name, year_level = student

            db.execute(
                """
                INSERT INTO students
                (student_id, user_id, full_name, year_level)
                VALUES (?, ?, ?, ?)
                """,
                (
                    student_id,
                    user_id,
                    student_name,
                    year_level,
                ),
            )


# --------------------------------------------------
# INSERT CURRICULUM SUBJECTS
# --------------------------------------------------

def seed_curriculum(db, rows):
    """Insert subjects and their prerequisite relationships."""

    for row in rows:
        db.execute(
            """
            INSERT INTO subjects
            (
                subject_code,
                title,
                units,
                year_level,
                semester,
                description
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                row["subject_code"].strip(),
                row["title"].strip(),
                float(row["units"]),
                int(row["year_level"]),
                int(row["semester"]),
                row.get("category", "").strip(),
            ),
        )

    for row in rows:
        subject_code = row["subject_code"].strip()
        prerequisites = row.get("prerequisites", "").strip()

        if not prerequisites or prerequisites.upper() == "NONE":
            continue

        for prerequisite_code in prerequisites.split(";"):
            prerequisite_code = prerequisite_code.strip()

            if prerequisite_code:
                db.execute(
                    """
                    INSERT INTO prerequisites
                    (subject_code, prerequisite_code)
                    VALUES (?, ?)
                    """,
                    (
                        subject_code,
                        prerequisite_code,
                    ),
                )


# --------------------------------------------------
# INSERT DEMO ENROLLMENTS
# --------------------------------------------------

def seed_demo_enrollments(db, rows):
    """Generate fictional academic histories for demo students."""

    random.seed(42)

    for student_id, _name, year_level in DEMO_STUDENTS:

        for subject in rows:
            subject_code = subject["subject_code"].strip()
            subject_year = int(subject["year_level"])
            subject_semester = int(subject["semester"])

            # Do not create enrollment records for future year levels.
            if subject_year > year_level:
                continue

            status = "completed"
            grade = round(random.choice(PASSING_GRADES), 2)

            # Failed-subject scenarios for demonstration.
            if (
                student_id == "26-LN-0004"
                and subject_code == "LN01_CC102"
            ):
                status, grade = "failed", 5.00

            elif (
                student_id == "26-LN-0005"
                and subject_code in ("LN01_CC301", "LN01_CC302")
            ):
                status, grade = "failed", 5.00

            elif (
                student_id == "26-LN-0006"
                and subject_code in ("LN01_CC501", "LN01_CC503")
            ):
                status, grade = "failed", 5.00

            elif (
                student_id == "26-LN-0007"
                and subject_code == "LN01_CC301"
            ):
                status, grade = "failed", 5.00

            elif (
                student_id == "26-LN-0009"
                and subject_code in ("LN01_CC401", "LN01_CC503")
            ):
                status, grade = "failed", 5.00

            # Ongoing subjects have no final grade yet.
            if (
                subject_year == year_level
                and subject_semester == 1
                and status == "completed"
                and subject_code in ("LN01_CC101", "LN01_CC102")
            ):
                status, grade = "ongoing", None

            db.execute(
                """
                INSERT INTO enrollments
                (
                    student_id,
                    subject_code,
                    status,
                    grade,
                    term
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    student_id,
                    subject_code,
                    status,
                    grade,
                    f"Year {subject_year} Semester {subject_semester}",
                ),
            )


# --------------------------------------------------
# DATABASE SAFETY CHECK
# --------------------------------------------------

def seed_demo_data_if_empty():
    """
    Seed demo data only when all protected tables are empty.

    Existing users, students, subjects, prerequisites, and
    enrollments are never updated or deleted by this function.
    """

    db = get_db()

    protected_tables = (
        "users",
        "students",
        "subjects",
        "prerequisites",
        "enrollments",
    )

    try:
        existing_records = {}

        # Check all protected tables before making any changes.
        for table in protected_tables:
            count = db.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            existing_records[table] = count

        # Stop if any protected table already contains records.
        if any(existing_records.values()):
            print(
                "Demo seeding skipped: existing user or academic "
                "records were detected."
            )
            print("Existing records:", existing_records)
            return

        # Load the curriculum before inserting anything.
        rows = load_curriculum()

        # Create demo records.
        seed_demo_accounts(db)
        seed_curriculum(db, rows)
        seed_demo_enrollments(db, rows)

        # Save everything together.
        db.commit()

        print("Render demo data initialized successfully.")

        # Display inserted record counts.
        for table in protected_tables:
            count = db.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            print(f"{table.capitalize()}: {count}")

    except Exception:
        db.rollback()
        raise

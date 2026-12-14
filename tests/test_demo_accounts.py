import tempfile
import unittest

from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from services.demo_accounts import DEMO_PASSWORD, STAFF, STUDENTS


class TestDemoAccountInitialization(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.database_path = self.tmp.name + "/demo-accounts.db"

    def tearDown(self):
        self.tmp.cleanup()

    def make_app(self, enabled):
        return create_app({
            "TESTING": True,
            "SECRET_KEY": "test",
            "DATABASE_PATH": self.database_path,
            "DEMO_ACCOUNTS_ENABLED": enabled,
        })

    def test_demo_initialization_can_be_disabled(self):
        app = self.make_app(False)
        with app.app_context():
            from models.database import get_db

            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM students").fetchone()[0], 0)

    def test_initialization_creates_all_demo_accounts_and_profiles(self):
        app = self.make_app(True)
        expected_roles = {
            f"student{index:02d}": "student"
            for index in range(1, len(STUDENTS) + 1)
        }
        expected_roles.update({username: role for username, role, _ in STAFF})

        with app.app_context():
            from models.database import get_db

            db = get_db()
            users = db.execute(
                "SELECT username,role,password_hash FROM users ORDER BY username"
            ).fetchall()
            self.assertEqual(len(users), 12)
            for user in users:
                self.assertEqual(user["role"], expected_roles[user["username"]])
                self.assertNotEqual(user["password_hash"], DEMO_PASSWORD)
                self.assertTrue(check_password_hash(user["password_hash"], DEMO_PASSWORD))

            profiles = db.execute(
                "SELECT student_id,full_name,year_level FROM students ORDER BY student_id"
            ).fetchall()
            expected_profiles = sorted(
                (student_id, full_name, year_level)
                for year_level, student_id, full_name in STUDENTS
            )
            self.assertEqual(
                [(row["student_id"], row["full_name"], row["year_level"]) for row in profiles],
                expected_profiles,
            )

    def test_reinitializing_does_not_duplicate_accounts_or_profiles(self):
        self.make_app(True)
        app = self.make_app(True)
        with app.app_context():
            from models.database import get_db

            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 12)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM students").fetchone()[0], 10)

    def test_existing_demo_account_password_and_details_are_not_overwritten(self):
        initial_app = self.make_app(False)
        original_hash = generate_password_hash("PreserveThisPass123!")
        with initial_app.app_context():
            from models.database import get_db

            get_db().execute(
                "INSERT INTO users(username,password_hash,role,full_name,email,student_id) "
                "VALUES(?,?,?,?,?,?)",
                (
                    "student01",
                    original_hash,
                    "student",
                    "Existing Account",
                    "existing@example.test",
                    "CUSTOM-001",
                ),
            )
            get_db().commit()

        app = self.make_app(True)
        with app.app_context():
            from models.database import get_db

            user = get_db().execute(
                "SELECT password_hash,role,full_name,email,student_id "
                "FROM users WHERE username=?",
                ("student01",),
            ).fetchone()
            self.assertEqual(
                tuple(user),
                (
                    original_hash,
                    "student",
                    "Existing Account",
                    "existing@example.test",
                    "CUSTOM-001",
                ),
            )
            self.assertTrue(check_password_hash(user["password_hash"], "PreserveThisPass123!"))
            self.assertEqual(
                get_db().execute(
                    "SELECT COUNT(*) FROM users WHERE username LIKE 'student%'"
                ).fetchone()[0],
                10,
            )
            self.assertEqual(
                get_db().execute(
                    "SELECT COUNT(*) FROM students WHERE student_id='26-LN-0001'"
                ).fetchone()[0],
                1,
            )

    def test_existing_student_profile_and_academic_records_are_preserved(self):
        initial_app = self.make_app(False)
        with initial_app.app_context():
            from models.database import get_db

            db = get_db()
            db.execute(
                "INSERT INTO students(student_id,full_name,program,year_level) "
                "VALUES(?,?,?,?)",
                ("26-LN-0001", "Existing Student Record", "Existing Program", 4),
            )
            db.execute(
                "INSERT INTO subjects(subject_code,title,units,year_level,semester) "
                "VALUES(?,?,?,?,?)",
                ("EXISTING101", "Existing Subject", 3, 1, 1),
            )
            db.execute(
                "INSERT INTO enrollments(student_id,subject_code,status,grade,term) "
                "VALUES(?,?,?,?,?)",
                ("26-LN-0001", "EXISTING101", "completed", 2.0, "SY2025-2026-Y1-S1"),
            )
            db.commit()
            original_profile = tuple(db.execute(
                "SELECT student_id,full_name,program,year_level FROM students "
                "WHERE student_id=?",
                ("26-LN-0001",),
            ).fetchone())
            original_subjects = [tuple(row) for row in db.execute(
                "SELECT subject_code,title,units,year_level,semester FROM subjects"
            ).fetchall()]
            original_enrollments = [tuple(row) for row in db.execute(
                "SELECT student_id,subject_code,status,grade,term FROM enrollments"
            ).fetchall()]

        app = self.make_app(True)
        with app.app_context():
            from models.database import get_db

            db = get_db()
            profile = tuple(db.execute(
                "SELECT student_id,full_name,program,year_level FROM students "
                "WHERE student_id=?",
                ("26-LN-0001",),
            ).fetchone())
            subjects = [tuple(row) for row in db.execute(
                "SELECT subject_code,title,units,year_level,semester FROM subjects"
            ).fetchall()]
            enrollments = [tuple(row) for row in db.execute(
                "SELECT student_id,subject_code,status,grade,term FROM enrollments"
            ).fetchall()]
            self.assertEqual(profile, original_profile)
            self.assertEqual(subjects, original_subjects)
            self.assertEqual(enrollments, original_enrollments)

    def test_all_demo_accounts_can_log_in_with_the_configured_password(self):
        app = self.make_app(True)
        client = app.test_client()
        usernames = [
            *(f"student{index:02d}" for index in range(1, len(STUDENTS) + 1)),
            *(username for username, _, _ in STAFF),
        ]

        for username in usernames:
            response = client.post(
                "/login",
                data={"username": username, "password": DEMO_PASSWORD},
            )
            self.assertEqual(response.status_code, 302, username)
            with client.session_transaction() as session:
                self.assertIsNotNone(session.get("user_id"), username)


if __name__ == "__main__":
    unittest.main()

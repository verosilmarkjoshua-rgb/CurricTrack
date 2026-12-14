import csv
import sqlite3
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from app import create_app
from services.deployment_initializer import CURRICULUM_PATH, _load_curriculum
from services.demo_accounts import STUDENTS
from services.demo_data import build_seed_enrollment_records


class TestDeploymentInitializer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.database_path = Path(self.tmp.name) / "deployment.db"

    def tearDown(self):
        self.tmp.cleanup()

    def make_app(self, *, curriculum=False, accounts=False, demo_data=False):
        return create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "DATABASE_PATH": str(self.database_path),
                "CURRICULUM_INIT_ENABLED": curriculum,
                "DEMO_ACCOUNTS_ENABLED": accounts,
                "DEMO_DATA_ENABLED": demo_data,
            }
        )

    def read_counts(self, app):
        with app.app_context():
            from models.database import get_db

            db = get_db()
            return {
                table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in (
                    "users",
                    "students",
                    "subjects",
                    "prerequisites",
                    "enrollments",
                )
            }

    def test_empty_database_gets_complete_original_demo_dataset_when_enabled(self):
        app = self.make_app(curriculum=True, accounts=True, demo_data=True)

        self.assertEqual(
            self.read_counts(app),
            {
                "users": 12,
                "students": 10,
                "subjects": 40,
                "prerequisites": 21,
                "enrollments": 176,
            },
        )
        summary = app.extensions["deployment_initialization"]
        self.assertEqual(summary["curriculum_subjects"]["inserted"], 40)
        self.assertEqual(summary["prerequisites"]["inserted"], 21)
        self.assertEqual(summary["demo_accounts"]["inserted"], 12)
        self.assertEqual(summary["demo_student_profiles"]["inserted"], 10)
        self.assertEqual(summary["demo_enrollments"]["inserted"], 176)
        self.assertEqual(summary["demo_enrollments"]["source_records"], 190)
        self.assertEqual(summary["demo_enrollments"]["skipped"], 0)
        self.assertEqual(summary["demo_enrollments"]["duplicate_source_rows"], 14)
        self.assertEqual(summary["demo_enrollments"]["rejected"], 0)
        self.assertEqual(
            summary["totals"],
            {
                "inserted": 259,
                "skipped": 0,
                "rejected": 0,
                "duplicate_source_rows": 14,
            },
        )
        self.assertEqual(summary["database_integrity"]["integrity_check"], "ok")
        self.assertEqual(
            [(row["year_level"], row["semester"], row["count"])
             for row in summary["subjects_per_term"]],
            [(year, semester, 5) for year in range(1, 5) for semester in (1, 2)],
        )

        with app.app_context():
            from models.database import get_db

            db = get_db()
            stored_subjects = db.execute(
                "SELECT subject_code,title,units,year_level,semester,description "
                "FROM subjects ORDER BY subject_code"
            ).fetchall()
            expected_subjects = sorted(
                (
                    row["subject_code"],
                    row["title"],
                    row["units"],
                    row["year_level"],
                    row["semester"],
                    row["category"],
                )
                for row in _load_curriculum()
            )
            self.assertEqual([tuple(row) for row in stored_subjects], expected_subjects)
            stored_prerequisites = {
                tuple(row)
                for row in db.execute(
                    "SELECT subject_code,prerequisite_code FROM prerequisites"
                ).fetchall()
            }
            self.assertEqual(
                stored_prerequisites,
                {
                    (row["subject_code"], prerequisite)
                    for row in _load_curriculum()
                    for prerequisite in row["prerequisites"]
                },
            )
            for student_id, subject_codes in (
                ("26-LN-0005", ("LN01_CC301", "LN01_CC302")),
                ("26-LN-0006", ("LN01_CC501", "LN01_CC503")),
            ):
                for subject_code in subject_codes:
                    row = db.execute(
                        "SELECT status,grade FROM enrollments "
                        "WHERE student_id=? AND subject_code=?",
                        (student_id, subject_code),
                    ).fetchone()
                    self.assertEqual((row["status"], row["grade"]), ("failed", 5.0))
            csv_preferred = db.execute(
                "SELECT status,grade FROM enrollments "
                "WHERE student_id=? AND subject_code=? AND term=?",
                ("26-LN-0007", "LN01_CC102", "2025-2026-1"),
            ).fetchone()
            self.assertEqual(
                (csv_preferred["status"], csv_preferred["grade"]),
                ("failed", 5.0),
            )
            equivalent_term_count = db.execute(
                "SELECT COUNT(*) FROM enrollments WHERE student_id=? AND subject_code=?",
                ("26-LN-0007", "LN01_CC102"),
            ).fetchone()[0]
            self.assertEqual(equivalent_term_count, 1)

    def test_authoritative_curriculum_has_all_eight_semesters(self):
        subjects = _load_curriculum()

        self.assertEqual(len(subjects), 40)
        counts = Counter((row["year_level"], row["semester"]) for row in subjects)
        self.assertEqual(set(counts), {(year, semester) for year in range(1, 5) for semester in (1, 2)})
        self.assertEqual(set(counts.values()), {5})
        with CURRICULUM_PATH.open(encoding="utf-8", newline="") as source:
            authoritative_rows = list(csv.DictReader(source))
        self.assertEqual(
            [(row["subject_code"], row["title"], row["category"], row["units"],
              row["year_level"], row["semester"])
             for row in subjects],
            [(row["subject_code"], row["title"], row["category"], float(row["units"]),
              int(row["year_level"]), int(row["semester"]))
             for row in authoritative_rows],
        )

    def test_missing_curriculum_and_prerequisite_are_restored_without_overwriting(self):
        initial = self.make_app(curriculum=True)
        with initial.app_context():
            from models.database import get_db

            db = get_db()
            db.execute(
                "UPDATE subjects SET title=? WHERE subject_code=?",
                ("Manually Maintained Title", "LN01_CC101"),
            )
            db.execute("DELETE FROM subjects WHERE subject_code=?", ("LN01_CC104",))
            db.execute(
                "DELETE FROM prerequisites WHERE subject_code=? AND prerequisite_code=?",
                ("LN01_CC201", "LN01_CC102"),
            )
            db.commit()

        repaired = self.make_app(curriculum=True)
        summary = repaired.extensions["deployment_initialization"]
        with repaired.app_context():
            from models.database import get_db

            db = get_db()
            self.assertEqual(
                db.execute(
                    "SELECT title FROM subjects WHERE subject_code=?",
                    ("LN01_CC101",),
                ).fetchone()[0],
                "Manually Maintained Title",
            )
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM subjects WHERE subject_code=?",
                    ("LN01_CC104",),
                ).fetchone()
            )
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM prerequisites WHERE subject_code=? AND prerequisite_code=?",
                    ("LN01_CC201", "LN01_CC102"),
                ).fetchone()
            )
        self.assertEqual(summary["curriculum_subjects"], {"inserted": 1, "skipped": 39, "rejected": 0})
        self.assertEqual(summary["prerequisites"], {"inserted": 1, "skipped": 20, "rejected": 0})
        self.assertTrue(Path(summary["backup_path"]).is_file())
        backup = sqlite3.connect(summary["backup_path"])
        try:
            self.assertIsNone(
                backup.execute(
                    "SELECT 1 FROM subjects WHERE subject_code=?",
                    ("LN01_CC104",),
                ).fetchone()
            )
            self.assertEqual(
                backup.execute(
                    "SELECT title FROM subjects WHERE subject_code=?",
                    ("LN01_CC101",),
                ).fetchone()[0],
                "Manually Maintained Title",
            )
        finally:
            backup.close()

    def test_enrollment_records_and_grades_are_preserved_and_repeats_are_idempotent(self):
        self.make_app(curriculum=True, accounts=True)
        with self.make_app(curriculum=True, accounts=True).app_context():
            from models.database import get_db

            db = get_db()
            db.execute(
                "INSERT INTO enrollments(student_id,subject_code,status,grade,term) "
                "VALUES(?,?,?,?,?)",
                ("26-LN-0003", "LN01_CC101", "completed", 1.0, "SY2025-2026-Y1-S1"),
            )
            db.commit()

        first = self.make_app(curriculum=True, accounts=True, demo_data=True)
        first_counts = self.read_counts(first)
        self.assertEqual(first_counts["enrollments"], 176)
        self.assertEqual(first.extensions["deployment_initialization"]["demo_enrollments"]["inserted"], 175)
        self.assertEqual(first.extensions["deployment_initialization"]["demo_enrollments"]["skipped"], 1)
        self.assertEqual(first.extensions["deployment_initialization"]["demo_enrollments"]["duplicate_source_rows"], 14)

        second = self.make_app(curriculum=True, accounts=True, demo_data=True)
        second_counts = self.read_counts(second)
        self.assertEqual(second_counts, first_counts)
        self.assertEqual(second.extensions["deployment_initialization"]["demo_enrollments"]["inserted"], 0)
        self.assertEqual(second.extensions["deployment_initialization"]["demo_enrollments"]["skipped"], 176)
        with second.app_context():
            from models.database import get_db

            db = get_db()
            rows = db.execute(
                "SELECT grade,status FROM enrollments "
                "WHERE student_id=? AND subject_code=? AND term=?",
                ("26-LN-0003", "LN01_CC101", "SY2025-2026-Y1-S1"),
            ).fetchall()
            self.assertEqual([tuple(row) for row in rows], [(1.0, "completed")])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_demo_records_match_the_existing_seed_scenarios(self):
        subjects = _load_curriculum()
        records = build_seed_enrollment_records(subjects, STUDENTS)

        self.assertEqual(len(records), 170)
        self.assertEqual(
            sum(row["status"] == "failed" for row in records),
            8,
        )
        identities = {
            (row["student_id"], row["subject_code"], row["term"])
            for row in records
        }
        self.assertEqual(len(identities), len(records))

    def test_demo_data_requires_all_safe_provisioning_prerequisites(self):
        with self.assertRaisesRegex(RuntimeError, "requires CURRICULUM_INIT_ENABLED"):
            self.make_app(demo_data=True)

    def test_disabled_provisioning_only_initializes_schema(self):
        app = self.make_app()

        self.assertEqual(
            self.read_counts(app),
            {"users": 0, "students": 0, "subjects": 0, "prerequisites": 0, "enrollments": 0},
        )


if __name__ == "__main__":
    unittest.main()

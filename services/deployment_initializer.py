"""Non-destructive, opt-in database provisioning for application startup."""

import csv
import json
import logging
import os
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from models.database import (
    SCHEMA,
    get_db,
    migrate_scheduling_sections,
    migrate_student_meeting_fields,
    migrate_student_schedules,
)
from pipeline.stages import CleanStage, ProcessStage, ValidateStage
from services.demo_accounts import STUDENTS, ensure_demo_accounts
from services.demo_data import build_seed_enrollment_records


LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CURRICULUM_PATH = PROJECT_ROOT / "data" / "raw" / "sample_curriculum.csv"
GRADE_HISTORY_PATH = PROJECT_ROOT / "data" / "raw" / "grade_history.csv"


def _enabled(value):
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def backup_existing_database(database_path):
    """Create a consistent SQLite backup before schema or data changes."""
    path = Path(database_path)
    if str(database_path) == ":memory:":
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        return None

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    suffix = path.suffix or ".sqlite3"
    backup_path = path.with_name(
        f"{path.stem}.pre-init-{timestamp}-{os.getpid()}{suffix}"
    )
    counter = 1
    while backup_path.exists():
        backup_path = path.with_name(
            f"{path.stem}.pre-init-{timestamp}-{os.getpid()}-{counter}{suffix}"
        )
        counter += 1

    source = sqlite3.connect(str(path))
    try:
        destination = sqlite3.connect(str(backup_path))
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()
    return str(backup_path)


def _load_curriculum():
    required = {
        "subject_code",
        "title",
        "category",
        "units",
        "year_level",
        "semester",
        "prerequisites",
    }
    try:
        with CURRICULUM_PATH.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                raise RuntimeError("The authoritative curriculum CSV has missing columns.")
            raw_rows = list(reader)
    except OSError as exc:
        raise RuntimeError(f"Unable to read authoritative curriculum: {CURRICULUM_PATH}") from exc

    subjects = []
    seen_codes = set()
    for line, row in enumerate(raw_rows, start=2):
        try:
            subject = {
                "subject_code": row["subject_code"].strip(),
                "title": row["title"].strip(),
                "category": row["category"].strip(),
                "units": float(row["units"]),
                "year_level": int(row["year_level"]),
                "semester": int(row["semester"]),
                "prerequisites": [
                    item.strip()
                    for item in row["prerequisites"].replace(";", ",").split(",")
                    if item.strip()
                ],
            }
        except (AttributeError, TypeError, ValueError) as exc:
            raise RuntimeError(f"Invalid curriculum value at CSV line {line}.") from exc

        code = subject["subject_code"]
        if (
            not code
            or not subject["title"]
            or not subject["category"]
            or subject["units"] <= 0
            or subject["year_level"] not in range(1, 5)
            or subject["semester"] not in (1, 2)
            or code in seen_codes
        ):
            raise RuntimeError(f"Invalid or duplicate curriculum subject at CSV line {line}.")
        seen_codes.add(code)
        subjects.append(subject)

    expected_terms = {(year, semester) for year in range(1, 5) for semester in (1, 2)}
    term_counts = Counter((row["year_level"], row["semester"]) for row in subjects)
    if (
        len(subjects) != 40
        or set(term_counts) != expected_terms
        or any(term_counts[term] != 5 for term in expected_terms)
    ):
        raise RuntimeError(
            "The authoritative curriculum must contain 40 subjects, five in each of eight semesters."
        )

    by_code = {subject["subject_code"]: subject for subject in subjects}
    edges = set()
    graph = {code: set() for code in by_code}
    for subject in subjects:
        for prerequisite in subject["prerequisites"]:
            edge = (subject["subject_code"], prerequisite)
            if prerequisite not in by_code or prerequisite == subject["subject_code"] or edge in edges:
                raise RuntimeError("The authoritative curriculum contains an invalid prerequisite.")
            edges.add(edge)
            graph[subject["subject_code"]].add(prerequisite)

    visiting = set()
    visited = set()

    def visit(code):
        if code in visiting:
            raise RuntimeError("The authoritative curriculum contains a prerequisite cycle.")
        if code in visited:
            return
        visiting.add(code)
        for prerequisite in graph[code]:
            visit(prerequisite)
        visiting.remove(code)
        visited.add(code)

    for code in graph:
        visit(code)
    return subjects


def _insert_missing_subjects(db, subjects):
    result = {"inserted": 0, "skipped": 0, "rejected": 0}
    with _transaction(db):
        for subject in subjects:
            exists = db.execute(
                "SELECT 1 FROM subjects WHERE subject_code=?",
                (subject["subject_code"],),
            ).fetchone()
            if exists:
                result["skipped"] += 1
                continue
            db.execute(
                "INSERT INTO subjects(subject_code,title,units,year_level,semester,description) "
                "VALUES(?,?,?,?,?,?)",
                (
                    subject["subject_code"],
                    subject["title"],
                    subject["units"],
                    subject["year_level"],
                    subject["semester"],
                    subject["category"],
                ),
            )
            result["inserted"] += 1
    return result


def _insert_missing_prerequisites(db, subjects):
    result = {"inserted": 0, "skipped": 0, "rejected": 0}
    with _transaction(db):
        existing = {
            (row["subject_code"], row["prerequisite_code"])
            for row in db.execute(
                "SELECT subject_code,prerequisite_code FROM prerequisites"
            ).fetchall()
        }
        for subject in subjects:
            code = subject["subject_code"]
            for prerequisite in subject["prerequisites"]:
                edge = (code, prerequisite)
                if edge in existing:
                    result["skipped"] += 1
                    continue
                subject_exists = db.execute(
                    "SELECT 1 FROM subjects WHERE subject_code=?",
                    (code,),
                ).fetchone()
                prerequisite_exists = db.execute(
                    "SELECT 1 FROM subjects WHERE subject_code=?",
                    (prerequisite,),
                ).fetchone()
                if not subject_exists or not prerequisite_exists:
                    result["rejected"] += 1
                    continue
                db.execute(
                    "INSERT INTO prerequisites(subject_code,prerequisite_code) VALUES(?,?)",
                    edge,
                )
                existing.add(edge)
                result["inserted"] += 1
    return result


def _load_demo_enrollments(subjects):
    try:
        with GRADE_HISTORY_PATH.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if not reader.fieldnames:
                raise RuntimeError("The authoritative grade-history CSV has no header.")
            sample_rows = list(reader)
    except OSError as exc:
        raise RuntimeError(f"Unable to read authoritative grade history: {GRADE_HISTORY_PATH}") from exc

    seed_rows = build_seed_enrollment_records(subjects, STUDENTS)
    sample_validation = ValidateStage().run(sample_rows)[0]
    seed_validation = ValidateStage().run(seed_rows)[0]
    sample_cleaned = CleanStage().run(sample_validation)[0]
    seed_cleaned = CleanStage().run(seed_validation)[0]
    sample_records = ProcessStage().run(sample_cleaned)[0]["records"]
    seed_records = ProcessStage().run(seed_cleaned)[0]["records"]

    subject_by_code = {subject["subject_code"]: subject for subject in subjects}
    merged = {}
    for row in seed_records:
        merged[_enrollment_identity(row, subject_by_code)] = row
    for row in sample_records:
        merged[_enrollment_identity(row, subject_by_code)] = row
    duplicates = (
        len(sample_validation["valid"])
        + len(seed_validation["valid"])
        - len(merged)
    )
    return (
        list(merged.values()),
        len(sample_validation["rejected"]) + len(seed_validation["rejected"]),
        duplicates,
        len(sample_rows) + len(seed_rows),
    )


def _enrollment_identity(row, subjects):
    term = str(row["term"]).strip()
    match = re.fullmatch(r"(?:SY)?(\d{4}-\d{4})(?:-Y(\d+))?-S?(\d+)", term, re.I)
    if not match:
        normalized_term = ("raw", term.casefold())
    else:
        subject = subjects.get(row["subject_code"])
        year_level = match.group(2)
        if year_level is None and subject is not None:
            year_level = str(subject["year_level"])
        normalized_term = (
            match.group(1),
            year_level,
            match.group(3),
        )
    return row["student_id"], row["subject_code"], normalized_term


def _insert_missing_demo_enrollments(db, subjects, prepared_records):
    records, invalid_count, duplicate_count, source_count = prepared_records
    subject_by_code = {subject["subject_code"]: subject for subject in subjects}
    result = {
        "inserted": 0,
        "skipped": 0,
        "rejected": invalid_count,
        "duplicate_source_rows": duplicate_count,
        "source_records": source_count,
    }
    demo_student_ids = {student_id for _, student_id, _ in STUDENTS}
    with _transaction(db):
        for row in records:
            if row["student_id"] not in demo_student_ids:
                result["rejected"] += 1
                continue
            student_exists = db.execute(
                "SELECT 1 FROM students WHERE student_id=?",
                (row["student_id"],),
            ).fetchone()
            subject_exists = db.execute(
                "SELECT 1 FROM subjects WHERE subject_code=?",
                (row["subject_code"],),
            ).fetchone()
            if not student_exists or not subject_exists:
                result["rejected"] += 1
                continue
            existing_terms = db.execute(
                "SELECT term FROM enrollments WHERE student_id=? AND subject_code=?",
                (row["student_id"], row["subject_code"]),
            ).fetchall()
            identity = _enrollment_identity(row, subject_by_code)
            if any(
                _enrollment_identity(
                    {**row, "term": existing["term"]},
                    subject_by_code,
                )
                == identity
                for existing in existing_terms
            ):
                result["skipped"] += 1
                continue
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
            result["inserted"] += 1
    return result


@contextmanager
def _transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except Exception:
        db.rollback()
        raise
    else:
        db.commit()


def _verify_integrity(db):
    integrity = [row[0] for row in db.execute("PRAGMA integrity_check").fetchall()]
    foreign_key_errors = db.execute("PRAGMA foreign_key_check").fetchall()
    if integrity != ["ok"] or foreign_key_errors:
        raise RuntimeError(
            "Database integrity verification failed "
            f"(integrity_check={integrity}, foreign_key_violations={len(foreign_key_errors)})."
        )
    return {"integrity_check": "ok", "foreign_key_violations": 0}



def _load_demo_calendar():
    """Load the local demo calendar snapshot shipped with the application."""
    path = PROJECT_ROOT / "data" / "raw" / "demo_calendar.json"
    try:
        with path.open(encoding="utf-8") as source:
            payload = json.load(source)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unable to read demo calendar records: {path}") from exc
    required = {
        "terms", "offerings", "sections", "meetings", "section_assignments",
        "student_schedules", "student_schedule_subjects",
        "student_schedule_meetings",
    }
    if not isinstance(payload, dict) or not required.issubset(payload):
        raise RuntimeError("The demo calendar file is missing required record groups.")
    return payload


def _insert_missing_demo_calendar(db, payload):
    """Provision demo term, offerings, class calendar and student timetables additively."""
    counts = {
        key: {"inserted": 0, "skipped": 0}
        for key in (
            "terms", "offerings", "sections", "meetings",
            "section_assignments", "student_schedules",
            "student_schedule_subjects", "student_schedule_meetings",
        )
    }
    chair = db.execute(
        "SELECT id FROM users WHERE username='chair01' AND role='chair'"
    ).fetchone()
    chair_id = chair["id"] if chair else None
    term_ids = {}

    with _transaction(db):
        for row in payload["terms"]:
            db.execute(
                "INSERT OR IGNORE INTO academic_terms"
                "(academic_year,semester,start_date,end_date,status,created_by) "
                "VALUES(?,?,?,?,?,?)",
                (row["academic_year"], row["semester"], row["start_date"],
                 row["end_date"], row["status"], chair_id),
            )
            term = db.execute(
                "SELECT id FROM academic_terms WHERE academic_year=? AND semester=?",
                (row["academic_year"], row["semester"]),
            ).fetchone()
            term_ids[(row["academic_year"], row["semester"])] = term["id"]
            counts["terms"]["inserted" if db.execute(
                "SELECT changes()"
            ).fetchone()[0] else "skipped"] += 1

        offering_ids = {}
        for row in payload["offerings"]:
            term_id = term_ids[(row["academic_year"], row["semester"])]
            before = db.total_changes
            db.execute(
                "INSERT OR IGNORE INTO subject_offerings(term_id,subject_code,color,status) "
                "VALUES(?,?,?,?)",
                (term_id, row["subject_code"], row["color"], row["status"]),
            )
            offering_ids[(row["academic_year"], row["semester"], row["subject_code"])] = db.execute(
                "SELECT id FROM subject_offerings WHERE term_id=? AND subject_code=?",
                (term_id, row["subject_code"]),
            ).fetchone()["id"]
            counts["offerings"]["inserted" if db.total_changes > before else "skipped"] += 1

        section_ids = {}
        for row in payload["sections"]:
            key = (row["academic_year"], row["semester"], row["subject_code"])
            offering_id = offering_ids[key]
            before = db.total_changes
            db.execute(
                "INSERT OR IGNORE INTO class_sections(offering_id,section_code,status) "
                "VALUES(?,?,?)",
                (offering_id, row["section_code"], row["status"]),
            )
            section_ids[key + (row["section_code"],)] = db.execute(
                "SELECT id FROM class_sections WHERE offering_id=? AND section_code=?",
                (offering_id, row["section_code"]),
            ).fetchone()["id"]
            counts["sections"]["inserted" if db.total_changes > before else "skipped"] += 1

        for row in payload["meetings"]:
            key = (row["academic_year"], row["semester"], row["subject_code"])
            offering_id = offering_ids[key]
            section_id = section_ids[key + (row["section_code"],)]
            exists = db.execute(
                "SELECT 1 FROM class_meetings WHERE section_id=? AND day_of_week=? "
                "AND start_time=? AND end_time=? AND COALESCE(room,'')=?",
                (section_id, row["day_of_week"], row["start_time"],
                 row["end_time"], row["room"] or ""),
            ).fetchone()
            if exists:
                counts["meetings"]["skipped"] += 1
            else:
                db.execute(
                    "INSERT INTO class_meetings"
                    "(offering_id,section_id,day_of_week,start_time,end_time,room) "
                    "VALUES(?,?,?,?,?,?)",
                    (offering_id, section_id, row["day_of_week"],
                     row["start_time"], row["end_time"], row["room"]),
                )
                counts["meetings"]["inserted"] += 1

        for row in payload["section_assignments"]:
            key = (row["academic_year"], row["semester"], row["subject_code"], row["section_code"])
            section_id = section_ids[key]
            before = db.total_changes
            db.execute(
                "INSERT OR IGNORE INTO student_section_assignments(student_id,section_id,assigned_by) "
                "VALUES(?,?,?)",
                (row["student_id"], section_id, chair_id),
            )
            counts["section_assignments"]["inserted" if db.total_changes > before else "skipped"] += 1

        schedule_ids = {}
        for row in payload["student_schedules"]:
            before = db.total_changes
            db.execute(
                "INSERT OR IGNORE INTO student_schedules"
                "(student_id,academic_year,semester,status,created_by) VALUES(?,?,?,?,?)",
                (row["student_id"], row["academic_year"], row["semester"],
                 row["status"], chair_id),
            )
            schedule_ids[(row["student_id"], row["academic_year"], row["semester"])] = db.execute(
                "SELECT id FROM student_schedules WHERE student_id=? AND academic_year=? AND semester=?",
                (row["student_id"], row["academic_year"], row["semester"]),
            ).fetchone()["id"]
            counts["student_schedules"]["inserted" if db.total_changes > before else "skipped"] += 1

        for row in payload["student_schedule_subjects"]:
            schedule_id = schedule_ids[(row["student_id"], row["academic_year"], row["semester"])]
            before = db.total_changes
            db.execute(
                "INSERT OR IGNORE INTO student_schedule_subjects"
                "(schedule_id,subject_code,subject_color) VALUES(?,?,?)",
                (schedule_id, row["subject_code"], row["subject_color"]),
            )
            counts["student_schedule_subjects"]["inserted" if db.total_changes > before else "skipped"] += 1

        for row in payload["student_schedule_meetings"]:
            schedule_id = schedule_ids[(row["student_id"], row["academic_year"], row["semester"])]
            exists = db.execute(
                "SELECT 1 FROM student_schedule_meetings WHERE schedule_id=? AND subject_code=? "
                "AND day_of_week=? AND start_time=? AND end_time=? AND COALESCE(room,'')=? "
                "AND class_type=? AND COALESCE(instructor,'')=?",
                (schedule_id, row["subject_code"], row["day_of_week"],
                 row["start_time"], row["end_time"], row["room"] or "",
                 row["class_type"], row["instructor"] or ""),
            ).fetchone()
            if exists:
                counts["student_schedule_meetings"]["skipped"] += 1
            else:
                db.execute(
                    "INSERT INTO student_schedule_meetings"
                    "(schedule_id,subject_code,day_of_week,start_time,end_time,class_type,"
                    "instructor,room,subject_color) VALUES(?,?,?,?,?,?,?,?,?)",
                    (schedule_id, row["subject_code"], row["day_of_week"],
                     row["start_time"], row["end_time"], row["class_type"],
                     row["instructor"], row["room"], row["subject_color"]),
                )
                counts["student_schedule_meetings"]["inserted"] += 1
    return counts


def initialize_deployment(app):
    """Back up, initialize schema, and run explicitly enabled safe provisioning."""
    database_path = app.config["DATABASE_PATH"]
    curriculum_enabled = _enabled(app.config.get("CURRICULUM_INIT_ENABLED", False))
    accounts_enabled = _enabled(app.config.get("DEMO_ACCOUNTS_ENABLED", False))
    demo_data_enabled = _enabled(app.config.get("DEMO_DATA_ENABLED", False))
    if demo_data_enabled and not (curriculum_enabled and accounts_enabled):
        raise RuntimeError(
            "DEMO_DATA_ENABLED requires CURRICULUM_INIT_ENABLED and DEMO_ACCOUNTS_ENABLED."
        )

    try:
        backup_path = backup_existing_database(database_path)
    except (OSError, sqlite3.Error) as exc:
        LOGGER.exception("Database backup failed; refusing to initialize the application.")
        raise RuntimeError("Database backup failed; initialization was aborted.") from exc
    subjects = []
    prepared_demo_enrollments = None
    prepared_demo_calendar = None
    if curriculum_enabled or demo_data_enabled:
        subjects = _load_curriculum()
    if demo_data_enabled:
        prepared_demo_enrollments = _load_demo_enrollments(subjects)
        prepared_demo_calendar = _load_demo_calendar()

    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA)
        migrate_student_meeting_fields(db)
        migrate_scheduling_sections(db)
        migrate_student_schedules(db)
        db.commit()
        summary = {
            "database_path": str(database_path),
            "backup_path": backup_path,
            "schema": "initialized",
            "curriculum_subjects": {"inserted": 0, "skipped": 0, "rejected": 0},
            "prerequisites": {"inserted": 0, "skipped": 0, "rejected": 0},
            "demo_accounts": {"inserted": 0, "skipped": 0, "rejected": 0},
            "demo_student_profiles": {"inserted": 0, "skipped": 0, "rejected": 0},
            "demo_calendar": {},
            "demo_enrollments": {
                "inserted": 0,
                "skipped": 0,
                "rejected": 0,
                "duplicate_source_rows": 0,
                "source_records": 0,
            },
        }

        if curriculum_enabled:
            summary["curriculum_subjects"] = _insert_missing_subjects(db, subjects)
            summary["prerequisites"] = _insert_missing_prerequisites(db, subjects)
        if accounts_enabled:
            account_summary = ensure_demo_accounts(db)
            summary["demo_accounts"] = account_summary["accounts"]
            summary["demo_student_profiles"] = account_summary["profiles"]
        if demo_data_enabled:
            summary["demo_enrollments"] = _insert_missing_demo_enrollments(
                db, subjects, prepared_demo_enrollments,
            )
            summary["demo_calendar"] = _insert_missing_demo_calendar(
                db, prepared_demo_calendar,
            )

        summary["database_integrity"] = _verify_integrity(db)
        summary["subject_count"] = db.execute(
            "SELECT COUNT(*) FROM subjects"
        ).fetchone()[0]
        summary["prerequisite_count"] = db.execute(
            "SELECT COUNT(*) FROM prerequisites"
        ).fetchone()[0]
        summary["enrollment_count"] = db.execute(
            "SELECT COUNT(*) FROM enrollments"
        ).fetchone()[0]
        summary["subjects_per_term"] = [
            {
                "year_level": row["year_level"],
                "semester": row["semester"],
                "count": row["count"],
            }
            for row in db.execute(
                "SELECT year_level,semester,COUNT(*) AS count FROM subjects "
                "GROUP BY year_level,semester ORDER BY year_level,semester"
            ).fetchall()
        ]
        record_summaries = (
            summary["curriculum_subjects"],
            summary["prerequisites"],
            summary["demo_accounts"],
            summary["demo_student_profiles"],
            summary["demo_enrollments"],
        )
        summary["totals"] = {
            key: sum(item.get(key, 0) for item in record_summaries)
            for key in ("inserted", "skipped", "rejected")
        }
        summary["totals"]["duplicate_source_rows"] = summary["demo_enrollments"][
            "duplicate_source_rows"
        ]

    LOGGER.info("Database initialization summary: %s", summary)
    app.extensions["deployment_initialization"] = summary
    return summary

"""Additive sample generator for individualized student timetables."""

import os
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models.database import (
    SCHEMA,
    migrate_scheduling_sections,
    migrate_student_meeting_fields,
    migrate_student_schedules,
)
from services.advising import AdvisingService
from services.scheduling import SchedulingService


MEETING_PATTERNS = (
    ("Monday", "08:00", "09:00"),
    ("Wednesday", "10:00", "11:00"),
    ("Friday", "13:00", "14:00"),
)


def create_schedule_samples(database_path):
    database_path = str(database_path)
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(database_path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    summary = {
        "term_id": None,
        "schedules_created": 0,
        "meetings_created": 0,
        "schedules_published": 0,
        "students_processed": 0,
        "schedules_skipped": 0,
    }

    try:
        db.executescript(SCHEMA)
        migrate_student_meeting_fields(db)
        migrate_scheduling_sections(db)
        migrate_student_schedules(db)

        term = db.execute(
            "SELECT * FROM academic_terms WHERE status!='archived' "
            "ORDER BY start_date DESC LIMIT 1"
        ).fetchone()
        if term is None:
            raise RuntimeError("Create an academic term before generating student schedules.")
        summary["term_id"] = term["id"]

        chair = db.execute(
            "SELECT id FROM users WHERE role='chair' ORDER BY id LIMIT 1"
        ).fetchone()
        created_by = chair["id"] if chair else None
        service = SchedulingService(db)
        advising = AdvisingService(db)
        students = db.execute(
            "SELECT student_id,full_name,year_level "
            "FROM students ORDER BY year_level,student_id"
        ).fetchall()

        for student_index, student in enumerate(students):
            summary["students_processed"] += 1
            existing_schedule = db.execute(
                "SELECT id FROM student_schedules "
                "WHERE student_id=? AND academic_year=? AND semester=?",
                (student["student_id"], term["academic_year"], term["semester"]),
            ).fetchone()
            schedule_id = service.ensure_student_schedule(
                student["student_id"],
                term["academic_year"],
                term["semester"],
                created_by,
            )
            if existing_schedule is None:
                summary["schedules_created"] += 1

            eligible = service.latest_eligible_subjects(
                student["student_id"], term["id"]
            )
            selected = eligible[student_index % max(len(eligible), 1):]
            if not selected:
                selected = eligible
            selected = selected[:2] if len(selected) > 2 else selected
            if not selected:
                summary["schedules_skipped"] += 1
                continue

            for subject_index, subject in enumerate(selected):
                code = subject["subject_code"]
                units = int(round(float(subject["units"])))
                existing_subject_meetings = db.execute(
                    "SELECT COUNT(*) FROM student_schedule_meetings "
                    "WHERE schedule_id=? AND subject_code=?",
                    (schedule_id, code),
                ).fetchone()[0]
                if existing_subject_meetings:
                    continue

                meeting_count = max(1, units)
                for meeting_offset in range(meeting_count):
                    day_index = (student_index + subject_index + meeting_offset) % 5
                    weekdays = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
                    day = weekdays[day_index]
                    hour = 8 + ((student_index + subject_index) % 8)
                    if hour > 16:
                        hour = 16
                    start = f"{hour:02d}:00"
                    end = f"{hour + 1:02d}:00"
                    room = f"Room {100 + (student_index % 5) * 10 + subject_index}"
                    try:
                        service.create_student_meeting(
                            schedule_id, code, day, start, end, room,
                            "LEC", f"Instructor {student_index + 1}"
                        )
                        summary["meetings_created"] += 1
                    except ValueError:
                        continue

            try:
                service.publish_student_schedule(schedule_id, term["id"])
                summary["schedules_published"] += 1
            except ValueError:
                service.save_student_schedule_draft(schedule_id)
                summary["schedules_skipped"] += 1

        db.commit()
        return summary
    finally:
        db.close()


if __name__ == "__main__":
    database_path = os.getenv(
        "DATABASE_PATH",
        str(PROJECT_ROOT / "instance" / "curriculum_advisor.db"),
    )
    print(create_schedule_samples(database_path))

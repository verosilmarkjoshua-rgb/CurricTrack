import sqlite3
from pathlib import Path
from flask import current_app, g

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
 password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('student','adviser','chair')),
 full_name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, student_id TEXT,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS students (
 student_id TEXT PRIMARY KEY, user_id INTEGER UNIQUE, full_name TEXT NOT NULL,
 program TEXT NOT NULL DEFAULT 'BS Information Technology', year_level INTEGER NOT NULL DEFAULT 1,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS subjects (
 subject_code TEXT PRIMARY KEY, title TEXT NOT NULL, units REAL NOT NULL CHECK(units > 0),
 year_level INTEGER NOT NULL, semester INTEGER NOT NULL CHECK(semester BETWEEN 1 AND 3),
 description TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS prerequisites (
 subject_code TEXT NOT NULL, prerequisite_code TEXT NOT NULL,
 PRIMARY KEY(subject_code, prerequisite_code),
 FOREIGN KEY(subject_code) REFERENCES subjects(subject_code) ON DELETE CASCADE,
 FOREIGN KEY(prerequisite_code) REFERENCES subjects(subject_code) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS enrollments (
 id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT NOT NULL, subject_code TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('completed','ongoing','enrolled','not_taken','failed')),
 grade REAL, term TEXT DEFAULT '', imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE,
 FOREIGN KEY(subject_code) REFERENCES subjects(subject_code) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS eligibility_results (
 id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT NOT NULL, subject_code TEXT NOT NULL,
 eligible INTEGER NOT NULL, reason TEXT NOT NULL, evaluated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS advising_sheets (
 id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT NOT NULL, adviser_id INTEGER,
 summary_json TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE,
 FOREIGN KEY(adviser_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS pipeline_runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT,
 status TEXT NOT NULL, message TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pipeline_stage_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL, stage TEXT NOT NULL,
 status TEXT NOT NULL, records_in INTEGER DEFAULT 0, records_out INTEGER DEFAULT 0,
 duration_ms REAL DEFAULT 0, message TEXT DEFAULT '',
 FOREIGN KEY(run_id) REFERENCES pipeline_runs(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS academic_terms (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 academic_year TEXT NOT NULL,
 semester TEXT NOT NULL,
 start_date TEXT NOT NULL,
 end_date TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('draft','active','archived')),
 created_by INTEGER,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(academic_year, semester),
 FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS subject_offerings (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 term_id INTEGER NOT NULL,
 subject_code TEXT NOT NULL,
 color TEXT NOT NULL DEFAULT '#168bff',
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','archived')),
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(term_id, subject_code),
 FOREIGN KEY(term_id) REFERENCES academic_terms(id) ON DELETE CASCADE,
 FOREIGN KEY(subject_code) REFERENCES subjects(subject_code) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS class_sections (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 offering_id INTEGER NOT NULL,
 section_code TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','archived')),
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(offering_id, section_code),
 FOREIGN KEY(offering_id) REFERENCES subject_offerings(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS class_meetings (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 offering_id INTEGER NOT NULL,
 section_id INTEGER NOT NULL,
 day_of_week TEXT NOT NULL CHECK(day_of_week IN ('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday')),
 start_time TEXT NOT NULL,
 end_time TEXT NOT NULL,
 room TEXT DEFAULT '',
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(offering_id) REFERENCES subject_offerings(id) ON DELETE CASCADE,
 FOREIGN KEY(section_id) REFERENCES class_sections(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS student_section_assignments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 student_id TEXT NOT NULL,
 section_id INTEGER NOT NULL,
 assigned_by INTEGER,
 assigned_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(student_id, section_id),
 FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE,
 FOREIGN KEY(section_id) REFERENCES class_sections(id) ON DELETE CASCADE,
 FOREIGN KEY(assigned_by) REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS student_schedule_assignments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 student_id TEXT NOT NULL,
 offering_id INTEGER NOT NULL,
 assigned_by INTEGER,
 assigned_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(student_id, offering_id),
 FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE,
 FOREIGN KEY(offering_id) REFERENCES subject_offerings(id) ON DELETE CASCADE,
 FOREIGN KEY(assigned_by) REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS student_schedules (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 student_id TEXT NOT NULL,
 academic_year TEXT NOT NULL,
 semester TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','archived')),
 eligibility_checked_at TEXT,
 created_by INTEGER,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 published_at TEXT,
 UNIQUE(student_id, academic_year, semester),
 FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE,
 FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS student_schedule_subjects (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 schedule_id INTEGER NOT NULL,
 subject_code TEXT NOT NULL,
 subject_color TEXT NOT NULL DEFAULT '#168bff',
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(schedule_id, subject_code),
 FOREIGN KEY(schedule_id) REFERENCES student_schedules(id) ON DELETE CASCADE,
 FOREIGN KEY(subject_code) REFERENCES subjects(subject_code) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS student_schedule_meetings (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 schedule_id INTEGER NOT NULL,
 subject_code TEXT NOT NULL,
 day_of_week TEXT NOT NULL,
 start_time TEXT NOT NULL,
 end_time TEXT NOT NULL,
 class_type TEXT NOT NULL DEFAULT 'LEC' CHECK(class_type IN ('LEC','LAB')),
 instructor TEXT DEFAULT '',
 room TEXT DEFAULT '',
 subject_color TEXT DEFAULT '#168bff',
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(schedule_id) REFERENCES student_schedules(id) ON DELETE CASCADE,
 FOREIGN KEY(subject_code) REFERENCES subjects(subject_code) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_student_schedules_student_term
 ON student_schedules(student_id,academic_year,semester);
CREATE INDEX IF NOT EXISTS idx_student_schedule_meetings_schedule
 ON student_schedule_meetings(schedule_id);
CREATE INDEX IF NOT EXISTS idx_student_schedule_meetings_room
 ON student_schedule_meetings(room,day_of_week,start_time,end_time);
CREATE INDEX IF NOT EXISTS idx_offerings_term ON subject_offerings(term_id);
CREATE INDEX IF NOT EXISTS idx_meetings_offering_day ON class_meetings(offering_id, day_of_week);
CREATE INDEX IF NOT EXISTS idx_assignments_student ON student_schedule_assignments(student_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sections_offering_code ON class_sections(offering_id, section_code COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_assignments_section_student ON student_section_assignments(section_id, student_id);
CREATE INDEX IF NOT EXISTS idx_section_assignments_student ON student_section_assignments(student_id);
CREATE TRIGGER IF NOT EXISTS prevent_duplicate_subject_section_assignment
BEFORE INSERT ON student_section_assignments
WHEN EXISTS (
 SELECT 1
 FROM student_section_assignments existing
 JOIN class_sections existing_section ON existing_section.id=existing.section_id
 JOIN subject_offerings existing_offering ON existing_offering.id=existing_section.offering_id
 JOIN class_sections new_section ON new_section.id=NEW.section_id
 JOIN subject_offerings new_offering ON new_offering.id=new_section.offering_id
 WHERE existing.student_id=NEW.student_id
 AND existing_section.id<>NEW.section_id
 AND existing_offering.term_id=new_offering.term_id
 AND existing_offering.subject_code=new_offering.subject_code
)
BEGIN
 SELECT RAISE(ABORT, 'Student is already assigned to another section of this subject in the term');
END;
"""

def get_db():
    if "db" not in g:
        path = current_app.config["DATABASE_PATH"]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA busy_timeout = 30000")
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    migrate_student_meeting_fields(db)
    migrate_scheduling_sections(db)
    migrate_student_schedules(db)
    db.commit()


def migrate_student_meeting_fields(db):
    columns = {row["name"] for row in db.execute("PRAGMA table_info(student_schedule_meetings)")}
    additions = {
        "class_type": "TEXT NOT NULL DEFAULT 'LEC'",
        "instructor": "TEXT DEFAULT ''",
        "subject_color": "TEXT DEFAULT '#168bff'",
    }
    for column, definition in additions.items():
        if column not in columns:
            db.execute(
                f"ALTER TABLE student_schedule_meetings ADD COLUMN {column} {definition}"
            )
    db.execute(
        "CREATE TABLE IF NOT EXISTS student_schedule_subjects (\n"
        " id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
        " schedule_id INTEGER NOT NULL,\n"
        " subject_code TEXT NOT NULL,\n"
        " subject_color TEXT NOT NULL DEFAULT '#168bff',\n"
        " created_at TEXT DEFAULT CURRENT_TIMESTAMP,\n"
        " updated_at TEXT DEFAULT CURRENT_TIMESTAMP,\n"
        " UNIQUE(schedule_id,subject_code)\n"
        ")"
    )
    db.execute(
        "INSERT OR IGNORE INTO student_schedule_subjects"
        "(schedule_id,subject_code,subject_color) "
        "SELECT schedule_id,subject_code,"
        "COALESCE(MIN(NULLIF(subject_color,'')),'#168bff') "
        "FROM student_schedule_meetings GROUP BY schedule_id,subject_code"
    )


def migrate_scheduling_sections(db):
    """Move existing offering meetings and assignments into per-offering sections."""
    columns = {row["name"] for row in db.execute("PRAGMA table_info(class_meetings)")}
    if "section_id" not in columns:
        db.execute(
            "ALTER TABLE class_meetings ADD COLUMN section_id INTEGER "
            "REFERENCES class_sections(id) ON DELETE CASCADE"
        )

    offering_ids = {
        row[0] for row in db.execute(
            "SELECT offering_id FROM class_meetings WHERE section_id IS NULL "
            "UNION SELECT offering_id FROM student_schedule_assignments"
        )
    }

    for offering_id in offering_ids:
        section = db.execute(
            "SELECT id FROM class_sections WHERE offering_id=? ORDER BY id LIMIT 1",
            (offering_id,),
        ).fetchone()
        if section is None:
            offering = db.execute(
                "SELECT o.status,s.units FROM subject_offerings o "
                "JOIN subjects s ON s.subject_code=o.subject_code WHERE o.id=?",
                (offering_id,),
            ).fetchone()
            if offering is None:
                continue
            section_cur = db.execute(
                "INSERT INTO class_sections(offering_id,section_code,status) VALUES(?, 'A', 'draft')",
                (offering_id,),
            )
            section_id = section_cur.lastrowid
            legacy_meetings = db.execute(
                "SELECT start_time,end_time FROM class_meetings WHERE offering_id=?",
                (offering_id,),
            ).fetchall()
            scheduled_minutes = 0
            valid_schedule = bool(legacy_meetings)
            for meeting in legacy_meetings:
                try:
                    start_hour, start_minute = (int(value) for value in meeting["start_time"].split(":"))
                    end_hour, end_minute = (int(value) for value in meeting["end_time"].split(":"))
                    duration = (end_hour * 60 + end_minute) - (start_hour * 60 + start_minute)
                    if duration <= 0:
                        valid_schedule = False
                        break
                    scheduled_minutes += duration
                except (AttributeError, TypeError, ValueError):
                    valid_schedule = False
                    break
            required_minutes = int(round(float(offering["units"]) * 60))
            if offering["status"] == "published" and valid_schedule and scheduled_minutes == required_minutes:
                db.execute(
                    "UPDATE class_sections SET status='published' WHERE id=?",
                    (section_id,),
                )
        else:
            section_id = section["id"]
        db.execute(
            "UPDATE class_meetings SET section_id=? "
            "WHERE offering_id=? AND section_id IS NULL",
            (section_id, offering_id),
        )

    db.execute(
        "INSERT OR IGNORE INTO student_section_assignments "
        "(student_id,section_id,assigned_by,assigned_at,updated_at) "
        "SELECT legacy.student_id,sections.id,legacy.assigned_by,legacy.assigned_at,legacy.updated_at "
        "FROM student_schedule_assignments legacy "
        "JOIN class_sections sections ON sections.offering_id=legacy.offering_id "
        "WHERE sections.id=(SELECT MIN(first_section.id) FROM class_sections first_section "
        "WHERE first_section.offering_id=legacy.offering_id)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_meetings_section_day ON class_meetings(section_id,day_of_week)"
    )
    db.commit()


def migrate_student_schedules(db):
    """Create individualized schedules from legacy section assignments without deleting them."""
    db.execute("CREATE TABLE IF NOT EXISTS student_schedules (\n"
               " id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
               " student_id TEXT NOT NULL,\n"
               " academic_year TEXT NOT NULL,\n"
               " semester TEXT NOT NULL,\n"
               " status TEXT NOT NULL DEFAULT 'draft',\n"
               " eligibility_checked_at TEXT,\n"
               " created_by INTEGER,\n"
               " created_at TEXT DEFAULT CURRENT_TIMESTAMP,\n"
               " updated_at TEXT DEFAULT CURRENT_TIMESTAMP,\n"
               " published_at TEXT,\n"
               " UNIQUE(student_id,academic_year,semester)\n"
               ")")
    db.execute("CREATE TABLE IF NOT EXISTS student_schedule_meetings (\n"
               " id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
               " schedule_id INTEGER NOT NULL,\n"
               " subject_code TEXT NOT NULL,\n"
               " day_of_week TEXT NOT NULL,\n"
               " start_time TEXT NOT NULL,\n"
               " end_time TEXT NOT NULL,\n"
               " class_type TEXT NOT NULL DEFAULT 'LEC',\n"
               " instructor TEXT DEFAULT '',\n"
               " room TEXT DEFAULT '',\n"
               " subject_color TEXT DEFAULT '#168bff',\n"
               " created_at TEXT DEFAULT CURRENT_TIMESTAMP,\n"
               " updated_at TEXT DEFAULT CURRENT_TIMESTAMP\n"
               ")")

    legacy_table_exists = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_section_assignments'"
    ).fetchone()
    if legacy_table_exists:
        rows = db.execute(
            "SELECT DISTINCT a.student_id,a.assigned_by,t.academic_year,t.semester,"
            "cs.status AS section_status "
            "FROM student_section_assignments a "
            "JOIN class_sections cs ON cs.id=a.section_id "
            "JOIN subject_offerings o ON o.id=cs.offering_id "
            "JOIN academic_terms t ON t.id=o.term_id"
        ).fetchall()
        for row in rows:
            existing = db.execute(
                "SELECT id,status FROM student_schedules "
                "WHERE student_id=? AND academic_year=? AND semester=?",
                (row["student_id"],row["academic_year"],row["semester"]),
            ).fetchone()
            if existing:
                schedule_id = existing["id"]
                status = existing["status"]
            else:
                status = "published" if row["section_status"] == "published" else "draft"
                cur = db.execute(
                    "INSERT INTO student_schedules"
                    "(student_id,academic_year,semester,status,created_by,published_at) "
                    "VALUES(?,?,?,?,?,?)",
                    (row["student_id"],row["academic_year"],row["semester"],status,row["assigned_by"],
                     None),
                )
                schedule_id = cur.lastrowid
                if status == "published":
                    db.execute(
                        "UPDATE student_schedules SET published_at=CURRENT_TIMESTAMP "
                        "WHERE id=?",
                        (schedule_id,),
                    )
            assignments = db.execute(
                "SELECT cs.*,o.subject_code,t.academic_year,t.semester "
                "FROM student_section_assignments a "
                "JOIN class_sections cs ON cs.id=a.section_id "
                "JOIN subject_offerings o ON o.id=cs.offering_id "
                "JOIN academic_terms t ON t.id=o.term_id "
                "WHERE a.student_id=? AND t.academic_year=? AND t.semester=?",
                (row["student_id"],row["academic_year"],row["semester"]),
            ).fetchall()
            for assignment in assignments:
                meetings = db.execute(
                    "SELECT * FROM class_meetings WHERE section_id=?",
                    (assignment["id"],),
                ).fetchall()
                for meeting in meetings:
                    duplicate = db.execute(
                        "SELECT 1 FROM student_schedule_meetings "
                        "WHERE schedule_id=? AND subject_code=? AND day_of_week=? "
                        "AND start_time=? AND end_time=? AND room=?",
                        (schedule_id,assignment["subject_code"],meeting["day_of_week"],
                         meeting["start_time"],meeting["end_time"],meeting["room"] or ""),
                    ).fetchone()
                    if not duplicate:
                        db.execute(
                            "INSERT INTO student_schedule_meetings"
                            "(schedule_id,subject_code,day_of_week,start_time,end_time,room) "
                            "VALUES(?,?,?,?,?,?)",
                            (schedule_id,assignment["subject_code"],meeting["day_of_week"],
                             meeting["start_time"],meeting["end_time"],meeting["room"] or ""),
                        )
    db.execute("CREATE INDEX IF NOT EXISTS idx_student_schedules_student_term "
               "ON student_schedules(student_id,academic_year,semester)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_student_schedule_meetings_schedule "
               "ON student_schedule_meetings(schedule_id)")

def init_app(app):
    app.teardown_appcontext(close_db)
    from services.deployment_initializer import initialize_deployment
    initialize_deployment(app)

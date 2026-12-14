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
"""

def get_db():
    if "db" not in g:
        path = current_app.config["DATABASE_PATH"]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()

def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()
        if app.config.get("DEMO_ACCOUNTS_ENABLED", False):
            from services.demo_accounts import ensure_demo_accounts
            ensure_demo_accounts(get_db())

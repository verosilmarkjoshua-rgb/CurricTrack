# Curriculum Checklist and Prerequisite Advisor

A Python Flask application that imports student grade history, identifies completed and remaining curriculum subjects, recommends subjects whose prerequisites are satisfied, checks unit load and generates a printable advising sheet.

**Live URL:** Not deployed yet. Deploy using the included `render.yaml` after pushing this repository to your GitHub account.

## 1. Project title, description, live URL and badges

- Project: Curriculum Checklist and Prerequisite Advisor
- Course: ELEC4 Python
- Live URL: pending owner deployment
- Repository: add your group's GitHub URL here

## 2. Problem statement, objectives and intended users

Irregular students may attempt to enroll in subjects without meeting prerequisites. Advisers currently check curriculum records and grade histories manually. This system centralizes curriculum data and imported grade history to support consistent advising.

Objectives: maintain subject and prerequisite records; import previous grades; identify completed and remaining subjects; recommend eligible subjects; check current unit load; and generate a printable advising sheet.

Users: Students (view own progress), academic advisers (review students and import grades), and program chair (manage curriculum and oversee records).

## 3. Features

- Role-based login and dashboards for students, advisers and program chair.
- Student registration; new public registrations are student-role accounts only.
- Curriculum subject catalog with prerequisites; program chairs can add, edit and delete subjects subject to academic-record and prerequisite constraints.
- CSV grade-history import; advisers do not manually key in grades.
- Passing-grade rule: grades `> 0` and `<= 3.00` pass; blank/invalid grades do not pass.
- Completed/remaining subject checklist and prerequisite-aware recommendations restricted to the next curriculum term after the latest recorded term (or the student’s starting semester when no history exists).
- Unit-load check (demo default maximum: 24 units; confirm the institution's actual policy).
- Printable advising sheet with imported grade history, completed/current/remaining subjects, next-term recommendations and unit-load check.
- Academic terms and individualized student timetables for the selected semester; each scheduled subject has a unit-based weekly-hour limit, Monday-Friday meetings, draft/publication state, and read-only personal/adviser calendars.
- Pipeline run log, REST API, Philippine public holiday API integration.
- Architecture and UI review pages.

Screenshots: add genuine desktop and mobile screenshots under `docs/screenshots/` before submission. The Compare page is a scaffold for your required before/after evidence; the project does not fabricate screenshots.

## 4. Tech stack and installed Python modules

- Python 3.11+
- Flask 3.1.2, Werkzeug 3.1.3, requests 2.32.5, python-dotenv 1.2.1, gunicorn 23.0.0
- SQLite database
- HTML, CSS, vanilla JavaScript
- Tests: Python `unittest`
- Hosting target: Render (deployment not performed automatically)

Run `pip list` and `pip freeze` in your activated virtual environment to record the actual installed versions used by your team. `requirements.txt` is the install manifest.

## 5. System architecture

See [`docs/architecture.html`](docs/architecture.html) and the deployed `/architecture` page. Layers: users → hosting → frontend → Flask backend/services → SQLite → Nager.Date API.

## 6. Pipeline

```mermaid
flowchart LR
 A[Acquire: uploaded CSV] --> B[Validate: schema, status, grade range]
 B -->|valid rows| C[Clean: normalize + deduplicate]
 B -->|invalid rows| R[Rejected rows + reason]
 C --> D[Process: passing-grade rule]
 D --> E[(SQLite + pipeline logs)]
 E --> F[Serve: REST API]
 F --> G[Dashboards + advising sheet]
```

- Acquire: read CSV upload.
- Validate: require student ID, subject code, status, grade and term; validate grade and status.
- Clean: trim values, normalize status and deduplicate with a set.
- Process: apply the institution's 3.00 passing threshold.
- Store: save valid rows using parameterized SQLite queries.
- Serve: expose data to dashboards and REST endpoints.

Full diagram and details: [`docs/pipeline.md`](docs/pipeline.md). The web Pipeline page displays the latest execution and per-stage logs.

## 7. Course topics map

| Required topic | Working location |
|---|---|
| Variables, data types, comments, arithmetic | `services/advising.py` `unit_load`; `models/domain.py` grade and unit calculations |
| Strings, numbers, methods, if/elif, loops | `pipeline/stages.py` validation and clean stages |
| Lists, tuples, dictionaries | `models/domain.py`, `services/advising.py`, API responses |
| Functions and modules | `pipeline/run.py`, `services/`, `models/` |
| Sets and membership | `models/domain.py` `evaluate_student`; `pipeline/stages.py` `CleanStage` |
| Exceptions and file I/O | `pipeline/stages.py` CSV acquire, custom `PipelineError`; `services/holidays.py` |
| Recursion | `models/domain.py` `PrerequisiteResolver.dependency_tree` traverses prerequisite chains |
| Classes, objects, constructors, methods | `models/domain.py` `Student`, `Subject`, `PrerequisiteResolver`; pipeline stages |
| Access modifiers | `models/domain.py` `AcademicRecord`: `_grade` is protected by convention and `__student_id` is private/name-mangled; `to_dict()` exposes the supported representation |
| Inheritance and polymorphism | `pipeline/stages.py` `PipelineStage`; subclasses override `process()` |
| Git/GitHub | Team must add real member commits, branches and pull requests; see section 17 |

## 8. RESTful API

All endpoints return JSON and use `{ "error": "..." }` for errors. Login uses the same session as the web interface.

| Method | Path | Description | Request body | Response | Required role |
|---|---|---|---|---|---|
| GET | `/api/subjects` | List curriculum and prerequisite data | none | `{ "data": [...] }` | Any signed-in user |
| GET | `/api/students` | List student records | none | `{ "data": [...] }` | Adviser / chair |
| POST | `/api/subjects` | Create a subject | `{"subject_code":"X101","title":"Intro","units":3,"year_level":1,"semester":1}` | 201 + created subject | Program chair |
| PUT | `/api/subjects/{subject_code}` | Update subject details | `{"title":"Updated title","units":3,"year_level":2,"semester":1}` | 200 + updated subject | Program chair |
| DELETE | `/api/subjects/{subject_code}` | Delete unreferenced subject | none | 204; 409 if academic records reference it | Program chair |
| GET | `/api/students/{student_id}/advising` | Completed, remaining, eligible and unit load | none | `{ "data": {...} }` | Own record for student; staff any student |
| POST | `/api/scheduling/sections` | Create a section for an existing subject offering | `{"offering_id":1,"section_code":"A"}` | 201 + section ID | Program chair |
| PUT | `/api/scheduling/sections/{section_id}` | Update section code or status | `{"section_code":"A","status":"published"}` | 200 + section ID; publishing requires exact weekly hours | Program chair |
| POST | `/api/scheduling/meetings` | Add a recurring meeting to a section | `{"section_id":1,"day_of_week":"Monday","start_time":"08:00","end_time":"09:00","room":"Room 1"}` | 201 + meeting ID; validates section hours and conflicts | Program chair |
| GET | `/api/scheduling/students/{student_id}/schedule` | Retrieve the student's published assigned sections and meetings | Optional `term_id` query | `{ "data": {"assignments": [...], "meetings": [...] } }` | Own schedule for student; staff any student |
| GET | `/api/pipeline/latest` | Latest pipeline run and stage logs | none | `{ "data": {"run":...,"stages":[...]} }` | Adviser / chair |

Status codes include 200, 201, 400, 401, 403, 404 and 409. The subject resource supports create, update and delete through the API; deletion is blocked when academic records reference the subject. The current browser UI exposes subject creation; use the REST API or add edit/delete controls for the live demonstration.

## 9. External APIs

- **Nager.Date Public Holidays API** — https://date.nager.at/ — retrieves Philippine public holidays for the term calendar; no API key. Backend request uses a 5-second timeout, normalizes returned fields, caches by year and raises a friendly error on service failure. Check the provider's current API version and terms before final presentation; the case-study guide notes v3 is scheduled to end on 31 January 2027.
- No payment provider: the system does not collect money, so payment integration is not applicable.

## 10. Installation and run

Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
pip list
python -m unittest discover -s tests -v
python app.py
```

Open http://127.0.0.1:5000. The Flask server is required because this project uses Python logic, SQLite and a REST API. `python -m http.server` only serves static files.

The example environment keeps all data provisioning disabled. To populate a disposable local demo database, explicitly enable `CURRICULUM_INIT_ENABLED`, `DEMO_ACCOUNTS_ENABLED`, and `DEMO_DATA_ENABLED` in `.env`, then start the application. Do not enable demo data for a database containing real student records.

## 11. Environment variables

| Variable | Purpose | Example |
|---|---|---|
| `SECRET_KEY` | Flask session signing key | random secret, never commit |
| `DATABASE_PATH` | SQLite file path | `instance/curriculum_advisor.db` |
| `FLASK_DEBUG` | Local debug switch | `1` locally; unset/0 in production |
| `CURRICULUM_INIT_ENABLED` | Insert missing original curriculum subjects and prerequisites | `false` by default |
| `DEMO_ACCOUNTS_ENABLED` | Create missing demo accounts and profiles without changing existing ones | `false` by default |
| `DEMO_DATA_ENABLED` | Insert missing sample and seed-scenario academic records | `false` by default; requires curriculum and demo accounts enabled |
| `TERM_CALENDAR_COUNTRY` | External calendar country code | `PH` |

## 12. Database setup and sample data

The application always creates missing SQLite tables at startup. Its additive scheduling migration creates class sections and section assignments, and maps existing offering-based meetings and assignments into a default section without dropping the legacy tables or deleting records. Optional, non-destructive provisioning is controlled by the three environment variables above. Before schema or data initialization, an existing database is backed up using SQLite's online backup API to a timestamped sibling file. Provisioning only inserts missing curriculum, prerequisite, demo-account, profile, and enrollment records; it does not update existing rows.

To populate the current database with ready sample sections and student assignments without deleting existing records:

```powershell
python scripts/create_schedule_samples.py
```

The generator creates Sections A, B, and C for eligible existing subject offerings, adds complete three-hour recurring schedules, publishes the sections, and assigns eligible saved students in small non-conflicting combinations. It is safe to rerun.

The authoritative curriculum is `data/raw/sample_curriculum.csv`: 40 original subjects across four years and eight semesters, with 21 prerequisite edges. The academic demo fixtures comprise `data/raw/grade_history.csv` and the deterministic fictional scenarios originally defined by `scripts/seed.py`. The safe startup path shares the scenario generator but never runs the destructive seed script. `data/raw/subjects.csv` and `data/processed/` are not present in this repository.

`python -m scripts.seed` remains a manual-only operation for a disposable development database. It deletes and rebuilds curriculum and enrollment records, and updates demo account details/passwords. Never run it automatically or against a production database.

| Table | Seed target |
|---|---:|
| users | Up to 12 expected demo users; existing users are preserved |
| students | Up to 10 expected demo profiles; existing profiles are preserved |
| subjects | 40 original curriculum subjects; only missing subjects are inserted |
| prerequisites | 21 original relationships; only missing relationships are inserted |
| enrollments | 176 unique rows from 190 source entries (20 CSV rows plus 170 original seed scenarios); 14 overlapping student/subject/academic-term entries are deduplicated with the explicit CSV history preferred |

All sample names, emails, and academic records are fictional. Never enable demo data on a production database containing real student records. Replace the demo unit limit and sample curriculum with officially approved rules before real use. Startup logs include aggregate insert/skip/reject counts and the configured database/backup paths, but do not include passwords or student names.

## 13. Testing

Run `python -m unittest discover -s tests -v`. Tests cover grade boundaries, prerequisite membership and recursion, subject validation, pipeline stages, inheritance/polymorphism, API authorization and payload validation, and mocked external API success/failure. Save the actual run output to `docs/test-results.txt` before submission. Tests do not depend on the live holiday API.

## 14. Deployment

A `render.yaml` and `Procfile` are included. The Blueprint configures `DATABASE_PATH=/var/data/curriculum_advisor.db` and declares a 1 GB persistent disk mounted at `/var/data`; the local development database under `instance/` is not copied to Render. SQLite files on the declared mounted path persist with that disk, while files outside it may be ephemeral. This repository inspection confirms the Blueprint declaration only; verify the disk attachment and live database path in the Render dashboard.

The Blueprint enables safe curriculum restoration and leaves `DEMO_ACCOUNTS_ENABLED` and `DEMO_DATA_ENABLED` off. For an isolated, intentionally public demonstration instance with no real records, enable both demo flags in Render's environment settings. Do not enable demo provisioning on a production service containing real student information; use a separate demo service/database instead. SQLite backups are written beside the configured database on the persistent disk and should be archived/rotated by the operator. Render services require the configured persistent disk plan; if SQLite's single-writer workload or deployment topology outgrows this setup, migrate to a managed PostgreSQL database.

Push the project to GitHub, create a Render Blueprint from the repository, confirm the disk and environment variables, then test the live workflow. The deployment is not complete until you have a working public URL and verify login, grade import, API, holiday calendar and academic-record PDF download. Never commit `.env` or real credentials.

## 15. AI slop vs. engineered comparison

Open `/compare`. The page contains a comparison framework and screenshot placeholders. Your team must retain the genuine first generated version in `ai-slop/`, capture both interfaces at the same desktop and mobile dimensions, test both versions, and fill the comparison table with evidence. The unreviewed version must never be deployed publicly. No fake screenshot or fabricated test result is included in this starter project.

| Area | Engineered implementation |
|---|---|
| Code structure | Flask routes separated from models, services and pipeline |
| Readability | Named service methods and pipeline stages |
| Validation | Server-side form/API and CSV checks |
| Error handling | Consistent JSON errors, custom pipeline/holiday exceptions |
| Security | Password hashes, session authentication, role checks, parameterized SQL |
| Accessibility | Semantic labels, responsive layout, visible focus states |
| Responsiveness | Desktop, tablet and phone breakpoints |
| Performance | SQLite indexes can be added as data grows; holiday results cached by year |
| Tests | unittest and mocked API calls |
| Documentation | README, architecture and pipeline docs |

## 16. AI usage disclosure

Disclose the AI tools actually used by your group, the prompts/tasks for which they were used, and the human review and tests performed. This project was generated with AI assistance and must be reviewed, understood, tested and adapted by the team before submission.

## 17. Contributors

| Member | GitHub username | Contribution |
|---|---|---|
| Add member name | Add username | Add actual role and commits |
| Add member name | Add username | Add actual role and commits |
| Add member name | Add username | Add actual role and commits |

Every member must push commits from their own GitHub account, work on a feature branch and participate in a reviewed pull request. A generated project archive does not create real GitHub contribution history.

## Latest interface and dashboard updates

- Student dashboard now separates **Current Subjects** from completed, eligible, and remaining subjects.
- Eligible subjects remain grouped by curriculum year level and semester.
- Text sizes, table readability, form labels, and spacing have been increased for easier reading.
- The **UI Review** page now presents a content-filled basic design beside the refined final design and lists the improvements.
- The UI Review examples use illustrative sample data. Capture screenshots from the running application and use real project data for formal submission evidence.

### Current subject classification

A subject is displayed under Current Subjects when its enrollment status is `ongoing` or `enrolled`. It is not counted as completed until a passing final grade is recorded. The configured passing rule remains 1.00 through 3.00.


## Demo curriculum and accounts

The seed data contains 40 sample subjects across four academic years and two semesters per year (8 semesters total): 3 IT subjects and 2 General Education subjects per semester. It includes 10 fictional student accounts: 2 in Year 1, 3 in Year 2, 2 in Year 3, and 3 in Year 4. Year 2-4 students have grade-history records for all earlier semesters, including selected failed subjects so prerequisite and irregular-student behavior can be tested.

Demo accounts use the existing hashed demo credential configured by the application. Do not publish demo credentials or enable demo accounts on a production service; rotate the credential before operating any public demo instance.

- Students: `student01` through `student10`
- Academic Adviser: `adviser01`
- Program Chair: `chair01`

Demo-account provisioning runs during application initialization only when
`DEMO_ACCOUNTS_ENABLED=true`. The local `.env.example` and included Render
blueprint explicitly enable it for demonstration deployments. Disable this
setting before deploying to a production environment that should not provide
public demo access. Startup provisioning adds missing accounts and student
profiles only; it does not run `scripts/seed.py` or reset curriculum or academic
records.

The curriculum is illustrative sample data, not an official institutional curriculum.

### Featured irregular-student scenario

The demo account `student06` (Jordan Mendoza) represents a Year 3, First Semester student.
He has completed prior-year subjects, passed four Year 3 First Semester subjects, and failed
`LN01_CC503` (Software Engineering). For Year 3, Second Semester, `LN01_CC602`
(Network Administration) and `LN01_CC603` (Information Assurance and Security) require
`LN01_CC503`, so they appear as blocked until the student retakes and passes it. The failed
subject appears in the retake-required list for the student, adviser, and printable advising sheet.


## Homepage and UI Review
- The public `/` route now uses the engineered CurricTrack homepage with the existing logo, navy/teal identity, primary account actions, academic progress preview, and feature cards.
- The `/compare` route presents a grayscale BEFORE · AI SLOP concept beside the AFTER · ENGINEERED DESIGN homepage direction. The BEFORE panel is explicitly labeled as a comparison concept rather than verified historical source evidence.


## Architecture
See [`docs/architecture.md`](docs/architecture.md) for the layered architecture, request flows, role boundaries, and configuration. Advising SQL is isolated in `repositories/`, while domain rules remain in `models/domain.py` and use-case coordination remains in `services/`.


### Branding
The main navigation uses the original user-provided CurricTrack logo and wordmark
(`static/img/currictrack-brand.webp`) without redrawing or altering the artwork.
The navigation sizing is responsive so the logo does not collide with navigation links.


### Consistent role-based interface
Student, Academic Adviser, and Program Chair pages share the same navigation,
color tokens, typography, cards, tables, forms, buttons, and responsive behavior.
Role-specific links and dashboard actions remain distinct. The supplied original
CurricTrack brand artwork is used unchanged in the shared navigation.

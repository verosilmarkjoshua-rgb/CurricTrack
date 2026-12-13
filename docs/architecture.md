# CurricTrack System Architecture

## Architecture style
CurricTrack uses a pragmatic layered Flask architecture. The existing Flask application factory and routes remain the HTTP/presentation boundary to preserve current URLs, templates, role dashboards, and API behavior. SQL for advising has been moved behind a repository, while prerequisite and academic decision rules remain in the domain/service layer.

## Layers and responsibilities

1. **Presentation / HTTP** — `app.py`, Jinja templates, static CSS/JavaScript, and JSON API endpoints. Handles requests, sessions, role checks, and responses.
2. **Application services** — `services/`. Coordinates use cases such as advising and Philippine holiday retrieval.
3. **Domain** — `models/domain.py`. Owns grade interpretation, academic records, and prerequisite eligibility rules. Passing grade is `0 < grade <= 3.00`.
4. **Data access** — `repositories/`. Encapsulates SQL used by services. `AdvisingRepository` provides subject, prerequisite, enrollment, student-year, unit-total, and advising-sheet persistence operations.
5. **Persistence** — `models/database.py` and SQLite. Owns schema initialization, connection lifecycle, and database constraints.
6. **Data pipeline** — `pipeline/`. Keeps the Acquire, Validate, Clean, Process, Store, and Serve stages separate from interactive web requests.

## Request flow

`Browser / API client → Flask route → service → domain rules + repository → SQLite → service result → template / JSON response`

## Grade-import flow

`Adviser CSV upload → pipeline stages → validation and processing → Store → SQLite → AdvisingService re-evaluates records → student/adviser dashboards`

## Role boundaries

- Student: view own progress and advising recommendations.
- Adviser: review student records, import official grade history, and generate advising records.
- Program Chair: maintain curriculum and prerequisites, and review system/pipeline information.

## Configuration

`MAX_UNITS_PER_TERM` is configurable through the environment. The default of 15 is a demonstration assumption based on five 3-unit subjects, not a claim about institutional policy. Set the value in the deployment environment after confirmation by the institution.

## Operational notes

- `create_app()` remains the application factory; `wsgi.py` and existing imports remain compatible.
- `/health` provides a lightweight deployment health check.
- Database migrations should be introduced before changing production schemas. Back up the SQLite database before seeding or applying schema changes.
- Keep secrets such as `SECRET_KEY` in environment variables.

## Future-safe next steps

1. Split route groups into Flask Blueprints while preserving endpoint names and URLs.
2. Add dedicated repositories for student, curriculum, and grade-import data.
3. Add migration tooling and transaction-focused integration tests.
4. Add a separate enrollment-plan entity before treating recommendations as confirmed enrollment.

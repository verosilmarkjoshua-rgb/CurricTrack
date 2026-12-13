
import csv, io, json, os
from functools import wraps
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, abort, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

from config import Config
from models.database import init_app, get_db
from models.domain import is_passing_grade
from services.advising import AdvisingService
from services.holidays import get_ph_holidays, HolidayServiceError


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    # Initialize database tables.
    init_app(app)

    # Initialize demo data only when explicitly enabled.
    # The initializer must check whether the curriculum is empty.
    # It must never delete or overwrite existing academic records.
    if os.getenv("ENABLE_DEMO_DATA", "0") == "1":
        from scripts.seed_render_data import seed_demo_data_if_empty

        with app.app_context():
            seed_demo_data_if_empty()

    @app.get('/health')
    def health_check():
        return jsonify(status='ok', service='CurricTrack')

    @app.context_processor
    def inject_user():
        return {"current_user": current_user(), "current_year": datetime.now().year}

    def current_user():
        if not session.get("user_id"):
            return None
        row = get_db().execute(
            "SELECT id,username,role,full_name,email,student_id FROM users WHERE id=?",
            (session["user_id"],)
        ).fetchone()
        return dict(row) if row else None

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user():
                if request.path.startswith('/api/'):
                    return jsonify(error="Authentication required"), 401
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    def roles_required(*roles):
        def decorator(view):
            @wraps(view)
            @login_required
            def wrapped(*args, **kwargs):
                if current_user()["role"] not in roles:
                    if request.path.startswith('/api/'):
                        return jsonify(error="You do not have permission for this action"), 403
                    abort(403)
                return view(*args, **kwargs)
            return wrapped
        return decorator

    @app.get('/')
    def index():
        if current_user():
            return redirect(url_for('dashboard'))
        return render_template('landing.html')

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            username = request.form.get('username', '').strip().lower()
            password = request.form.get('password', '')
            user = get_db().execute(
                "SELECT * FROM users WHERE username=?",
                (username,)
            ).fetchone()

            if user and check_password_hash(user['password_hash'], password):
                session.clear()
                session['user_id'] = user['id']
                flash('Welcome back!', 'success')
                return redirect(url_for('dashboard'))

            flash('Invalid username or password.', 'danger')

        return render_template('login.html')

    @app.post('/logout')
    @login_required
    def logout():
        session.clear()
        flash('You have signed out.', 'success')
        return redirect(url_for('index'))

    @app.route('/register', methods=['GET', 'POST'])
    def register():
        if request.method == 'POST':
            db = get_db()
            username = request.form.get('username', '').strip().lower()
            name = request.form.get('full_name', '').strip()
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '')
            student_id = request.form.get('student_id', '').strip()

            if not all([username, name, email, password]) or len(password) < 8:
                flash('Complete all fields. Password must contain at least 8 characters.', 'danger')
            elif db.execute(
                'SELECT 1 FROM users WHERE username=? OR email=?',
                (username, email)
            ).fetchone():
                flash('Username or email is already registered.', 'danger')
            else:
                try:
                    cur = db.execute(
                        "INSERT INTO users(username,password_hash,role,full_name,email,student_id) VALUES(?,?,?,?,?,?)",
                        (username, generate_password_hash(password), 'student', name, email, student_id or None)
                    )

                    if student_id:
                        db.execute(
                            "INSERT OR IGNORE INTO students(student_id,user_id,full_name) VALUES(?,?,?)",
                            (student_id, cur.lastrowid, name)
                        )

                    db.commit()
                    session['user_id'] = cur.lastrowid
                    flash('Student account created.', 'success')
                    return redirect(url_for('dashboard'))

                except Exception:
                    db.rollback()
                    flash('Unable to create account. Check your details.', 'danger')

        return render_template('register.html')

    @app.get('/dashboard')
    @login_required
    def dashboard():
        user = current_user()
        db = get_db()

        if user['role'] == 'student':
            sid = user.get('student_id')

            if not sid:
                flash('Your account is not linked to a student record. Contact an adviser.', 'warning')

            result = AdvisingService().evaluate(sid) if sid and db.execute(
                'SELECT 1 FROM students WHERE student_id=?',
                (sid,)
            ).fetchone() else None

            load = AdvisingService().unit_load(sid) if result else None

            return render_template(
                'student_dashboard.html',
                result=result,
                load=load,
                student_id=sid
            )

        counts = {
            "students": db.execute('SELECT COUNT(*) FROM students').fetchone()[0],
            "subjects": db.execute('SELECT COUNT(*) FROM subjects').fetchone()[0],
            "enrollments": db.execute('SELECT COUNT(*) FROM enrollments').fetchone()[0],
            "users": db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        }

        recent = db.execute(
            "SELECT student_id,subject_code,status,grade,term FROM enrollments ORDER BY id DESC LIMIT 8"
        ).fetchall()

        subjects = AdvisingService().get_subjects()
        curriculum_terms = []

        for subject in subjects:
            year = int(subject.get('year_level') or 1)
            semester = int(subject.get('semester') or 1)
            key = (year, semester)

            group = next(
                (item for item in curriculum_terms
                 if (item['year_level'], item['semester']) == key),
                None
            )

            if group is None:
                year_name = {
                    1: 'First',
                    2: 'Second',
                    3: 'Third',
                    4: 'Fourth'
                }.get(year, f'{year}th')

                semester_name = {
                    1: 'First Semester',
                    2: 'Second Semester',
                    3: 'Summer'
                }.get(semester, 'Semester')

                group = {
                    'year_level': year,
                    'semester': semester,
                    'label': f'{year_name} Year · {semester_name}',
                    'subjects': [],
                    'units': 0
                }
                curriculum_terms.append(group)

            group['subjects'].append(subject)
            group['units'] += float(subject.get('units') or 0)

        if user['role'] == 'chair':
            counts['it_subjects'] = sum(
                1 for item in subjects
                if (item.get('description') or '').lower() == 'it'
            )

            counts['gened_subjects'] = sum(
                1 for item in subjects
                if 'general' in (item.get('description') or '').lower()
                or 'gen ed' in (item.get('description') or '').lower()
            )

            return render_template(
                'chair_dashboard.html',
                counts=counts,
                recent=recent,
                curriculum_terms=curriculum_terms
            )

        student_rows = db.execute(
            'SELECT student_id,full_name,program,year_level FROM students ORDER BY full_name LIMIT 10'
        ).fetchall()

        student_summaries = []
        service = AdvisingService()

        for student in student_rows:
            progress = service.evaluate(student['student_id'])
            student_summaries.append({
                'student': student,
                'completed': len(progress['completed']),
                'total': len(subjects),
                'eligible': len(progress['eligible'])
            })

        return render_template(
            'adviser_dashboard.html',
            counts=counts,
            recent=recent,
            student_summaries=student_summaries
        )

    @app.get('/students')
    @roles_required('adviser', 'chair')
    def students():
        rows = get_db().execute(
            "SELECT * FROM students ORDER BY full_name"
        ).fetchall()
        return render_template('students.html', students=rows)

    @app.get('/students/<student_id>')
    @roles_required('adviser', 'chair')
    def student_detail(student_id):
        db = get_db()
        student = db.execute(
            'SELECT * FROM students WHERE student_id=?',
            (student_id,)
        ).fetchone()

        if not student:
            abort(404)

        service = AdvisingService()
        result = service.evaluate(student_id)
        load = service.unit_load(student_id)
        history = service.get_enrollments(student_id)

        return render_template(
            'student_detail.html',
            student=student,
            result=result,
            load=load,
            history=history
        )

    @app.get('/curriculum')
    @login_required
    def curriculum():
        subjects = AdvisingService().get_subjects()
        return render_template('curriculum.html', subjects=subjects)

    @app.route('/subjects/new', methods=['GET', 'POST'])
    @roles_required('chair')
    def subject_new():
        if request.method == 'POST':
            code = request.form.get('subject_code', '').strip().upper()
            title = request.form.get('title', '').strip()

            try:
                units = float(request.form.get('units', '0'))
                year = int(request.form.get('year_level', '1'))
                sem = int(request.form.get('semester', '1'))

                if not code or not title or units <= 0 or year < 1 or sem not in (1, 2, 3):
                    raise ValueError

                db = get_db()
                db.execute(
                    'INSERT INTO subjects(subject_code,title,units,year_level,semester,description) VALUES(?,?,?,?,?,?)',
                    (code, title, units, year, sem, request.form.get('description', '').strip())
                )

                for pre in request.form.get('prerequisites', '').replace(';', ',').split(','):
                    pre = pre.strip().upper()
                    if pre:
                        db.execute(
                            'INSERT INTO prerequisites(subject_code,prerequisite_code) VALUES(?,?)',
                            (code, pre)
                        )

                db.commit()
                flash('Subject created.', 'success')
                return redirect(url_for('curriculum'))

            except (ValueError, Exception) as exc:
                get_db().rollback()
                flash(
                    f'Unable to save subject. Check the code, units, semester and prerequisite codes. ({exc})',
                    'danger'
                )

        return render_template('subject_form.html')

    @app.route('/subjects/<subject_code>/edit', methods=['GET', 'POST'])
    @roles_required('chair')
    def subject_edit(subject_code):
        db = get_db()
        row = db.execute(
            'SELECT * FROM subjects WHERE subject_code=?',
            (subject_code,)
        ).fetchone()

        if not row:
            abort(404)

        subject = dict(row)
        subject['prerequisites'] = [
            r['prerequisite_code']
            for r in db.execute(
                'SELECT prerequisite_code FROM prerequisites WHERE subject_code=?',
                (subject_code,)
            ).fetchall()
        ]

        if request.method == 'POST':
            title = request.form.get('title', '').strip()
            prerequisites = []

            try:
                units = float(request.form.get('units', '0'))
                year = int(request.form.get('year_level', '1'))
                sem = int(request.form.get('semester', '1'))
                category = request.form.get('description', '').strip()

                if not title or units <= 0 or year < 1 or sem not in (1, 2, 3):
                    raise ValueError('Enter a title, positive units, valid year and semester.')

                prerequisites = [
                    v.strip().upper()
                    for v in request.form.get('prerequisites', '').replace(';', ',').split(',')
                    if v.strip()
                ]

                if subject_code in prerequisites:
                    raise ValueError('A subject cannot be its own prerequisite.')

                db.execute(
                    'UPDATE subjects SET title=?,units=?,year_level=?,semester=?,description=? WHERE subject_code=?',
                    (title, units, year, sem, category, subject_code)
                )

                db.execute(
                    'DELETE FROM prerequisites WHERE subject_code=?',
                    (subject_code,)
                )

                for prerequisite in prerequisites:
                    db.execute(
                        'INSERT INTO prerequisites(subject_code,prerequisite_code) VALUES(?,?)',
                        (subject_code, prerequisite)
                    )

                db.commit()
                flash('Subject updated successfully.', 'success')
                return redirect(url_for('curriculum'))

            except Exception as exc:
                db.rollback()
                flash(
                    f'Unable to update subject. Check prerequisite codes and entered values. ({exc})',
                    'danger'
                )
                subject.update(dict(
                    title=title,
                    units=request.form.get('units'),
                    year_level=request.form.get('year_level'),
                    semester=request.form.get('semester'),
                    description=request.form.get('description'),
                    prerequisites=prerequisites
                ))

        return render_template('subject_form.html', subject=subject, editing=True)

    @app.post('/subjects/<subject_code>/delete')
    @roles_required('chair')
    def subject_delete(subject_code):
        db = get_db()

        if not db.execute(
            'SELECT 1 FROM subjects WHERE subject_code=?',
            (subject_code,)
        ).fetchone():
            abort(404)

        has_records = db.execute(
            'SELECT 1 FROM enrollments WHERE subject_code=? LIMIT 1',
            (subject_code,)
        ).fetchone()

        is_prerequisite = db.execute(
            'SELECT 1 FROM prerequisites WHERE prerequisite_code=? LIMIT 1',
            (subject_code,)
        ).fetchone()

        if has_records or is_prerequisite:
            flash(
                'This subject cannot be deleted because it is used by student academic records or as another subject prerequisite.',
                'danger'
            )
        else:
            try:
                db.execute(
                    'DELETE FROM subjects WHERE subject_code=?',
                    (subject_code,)
                )
                db.commit()
                flash('Subject deleted.', 'success')
            except Exception:
                db.rollback()
                flash('Unable to delete this subject. Review its curriculum references first.', 'danger')

        return redirect(url_for('curriculum'))

    @app.route('/imports/grades', methods=['GET', 'POST'])
    @roles_required('adviser')
    def import_grades():
        if request.method == 'POST':
            upload = request.files.get('file')

            if not upload or not upload.filename.lower().endswith('.csv'):
                flash('Choose a CSV file.', 'danger')
            else:
                from pipeline.run import run_pipeline
                import tempfile

                raw = upload.read().decode('utf-8-sig')

                with tempfile.NamedTemporaryFile(
                    mode='w',
                    encoding='utf-8',
                    newline='',
                    suffix='.csv',
                    delete=False
                ) as tmp:
                    tmp.write(raw)
                    path = tmp.name

                outcome = run_pipeline(path)
                os.unlink(path)

                if outcome['status'] == 'done':
                    imported = outcome['result']['imported']
                    rejected = outcome['result']['rejected']
                    flash(
                        f'Import completed: {imported} records saved; {len(rejected)} row(s) rejected.',
                        'success'
                    )

                    if rejected:
                        session['import_rejections'] = rejected
                else:
                    flash('Import failed. Review the pipeline logs.', 'danger')

                return redirect(url_for('import_grades'))

        return render_template(
            'import_grades.html',
            rejections=session.pop('import_rejections', [])
        )

    @app.get('/advising/<student_id>/print')
    @roles_required('adviser', 'chair')
    def print_advising(student_id):
        db = get_db()
        student = db.execute(
            'SELECT * FROM students WHERE student_id=?',
            (student_id,)
        ).fetchone()

        if not student:
            abort(404)

        service = AdvisingService()
        result = service.evaluate(student_id)
        load = service.unit_load(student_id)
        sheet_id, payload = service.save_advising_sheet(
            student_id,
            current_user()['id']
        )
        history = service.get_enrollments(student_id)

        return render_template(
            'advising_print.html',
            student=student,
            result=result,
            load=load,
            history=history,
            sheet_id=sheet_id,
            now=datetime.now()
        )

    @app.get('/pipeline')
    @roles_required('adviser', 'chair')
    def pipeline_page():
        db = get_db()
        run = db.execute(
            'SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 1'
        ).fetchone()

        logs = db.execute(
            'SELECT * FROM pipeline_stage_logs WHERE run_id=? ORDER BY id',
            (run['id'],)
        ).fetchall() if run else []

        return render_template('pipeline.html', run=run, logs=logs)

    @app.post('/pipeline/run')
    @roles_required('chair')
    def pipeline_execute():
        from pipeline.run import run_pipeline

        result = run_pipeline()
        flash(
            f"Pipeline {result['status']}: run #{result['run_id']}",
            'success' if result['status'] == 'done' else 'danger'
        )
        return redirect(url_for('pipeline_page'))

    @app.get('/calendar')
    @login_required
    def calendar():
        year = request.args.get('year', str(datetime.now().year))

        try:
            holidays = get_ph_holidays(int(year))
            error = None
        except (HolidayServiceError, ValueError):
            holidays = []
            error = 'Holiday calendar is currently unavailable. You can still use the advising system.'

        return render_template(
            'calendar.html',
            holidays=holidays,
            year=year,
            error=error
        )

    @app.get('/architecture')
    def architecture():
        return render_template('architecture.html')

    @app.get('/compare')
    def compare():
        return render_template('compare.html')

    # REST API: all write endpoints validate payloads and return a consistent JSON error shape.
    @app.get('/api/subjects')
    @login_required
    def api_subjects():
        return jsonify(data=AdvisingService().get_subjects())

    @app.post('/api/subjects')
    @roles_required('chair')
    def api_subject_create():
        data = request.get_json(silent=True) or {}

        try:
            code = str(data.get('subject_code', '')).strip().upper()
            title = str(data.get('title', '')).strip()
            units = float(data.get('units', 0))
            year = int(data.get('year_level', 1))
            sem = int(data.get('semester', 1))

            if not code or not title or units <= 0 or year < 1 or sem not in (1, 2, 3):
                raise ValueError(
                    'Valid subject_code, title, units, year_level and semester are required'
                )

            db = get_db()
            db.execute(
                'INSERT INTO subjects(subject_code,title,units,year_level,semester) VALUES(?,?,?,?,?)',
                (code, title, units, year, sem)
            )
            db.commit()

            return jsonify(data={
                "subject_code": code,
                "title": title,
                "units": units
            }), 201

        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except Exception:
            get_db().rollback()
            return jsonify(
                error='Subject code already exists or data violates a database rule'
            ), 409

    @app.put('/api/subjects/<subject_code>')
    @roles_required('chair')
    def api_subject_update(subject_code):
        data = request.get_json(silent=True) or {}

        try:
            title = str(data.get('title', '')).strip()
            units = float(data.get('units', 0))
            year = int(data.get('year_level', 1))
            sem = int(data.get('semester', 1))

            if not title or units <= 0 or year < 1 or sem not in (1, 2, 3):
                raise ValueError(
                    'Valid title, positive units, year_level and semester are required'
                )

            db = get_db()
            cur = db.execute(
                'UPDATE subjects SET title=?,units=?,year_level=?,semester=? WHERE subject_code=?',
                (title, units, year, sem, subject_code)
            )

            if cur.rowcount == 0:
                return jsonify(error='Subject not found'), 404

            db.commit()

            return jsonify(data={
                'subject_code': subject_code,
                'title': title,
                'units': units,
                'year_level': year,
                'semester': sem
            }), 200

        except ValueError as exc:
            return jsonify(error=str(exc)), 400

    @app.delete('/api/subjects/<subject_code>')
    @roles_required('chair')
    def api_subject_delete(subject_code):
        db = get_db()

        if not db.execute(
            'SELECT 1 FROM subjects WHERE subject_code=?',
            (subject_code,)
        ).fetchone():
            return jsonify(error='Subject not found'), 404

        try:
            db.execute(
                'DELETE FROM subjects WHERE subject_code=?',
                (subject_code,)
            )
            db.commit()
            return '', 204
        except Exception:
            db.rollback()
            return jsonify(
                error='Subject cannot be deleted while referenced by academic records'
            ), 409

    @app.get('/api/students')
    @roles_required('adviser', 'chair')
    def api_students():
        rows = get_db().execute(
            'SELECT student_id,full_name,program,year_level FROM students ORDER BY full_name'
        ).fetchall()

        return jsonify(data=[dict(row) for row in rows])

    @app.get('/api/students/<student_id>/advising')
    @roles_required('student', 'adviser', 'chair')
    def api_advising(student_id):
        user = current_user()

        if user['role'] == 'student' and user.get('student_id') != student_id:
            return jsonify(error='You can only view your own advising record'), 403

        if not get_db().execute(
            'SELECT 1 FROM students WHERE student_id=?',
            (student_id,)
        ).fetchone():
            return jsonify(error='Student not found'), 404

        result = AdvisingService().evaluate(student_id)
        load = AdvisingService().unit_load(student_id)

        return jsonify(data={
            "student_id": student_id,
            "completed": sorted(result['completed']),
            "remaining": sorted(result['remaining']),
            "eligible": [s['subject_code'] for s in result['eligible']],
            "unit_load": load
        })

    @app.get('/api/pipeline/latest')
    @roles_required('adviser', 'chair')
    def api_pipeline_latest():
        db = get_db()
        run = db.execute(
            'SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 1'
        ).fetchone()

        if not run:
            return jsonify(data=None)

        logs = db.execute(
            'SELECT stage,status,records_in,records_out,duration_ms,message FROM pipeline_stage_logs WHERE run_id=?',
            (run['id'],)
        ).fetchall()

        return jsonify(data={
            "run": dict(run),
            "stages": [dict(r) for r in logs]
        })

    @app.errorhandler(404)
    def not_found(_):
        if request.path.startswith('/api/'):
            return jsonify(error='Resource not found'), 404

        return render_template(
            'error.html',
            code=404,
            message='The page you requested could not be found.'
        ), 404

    @app.errorhandler(403)
    def forbidden(_):
        if request.path.startswith('/api/'):
            return jsonify(error='Forbidden'), 403

        return render_template(
            'error.html',
            code=403,
            message='You do not have permission to view this page.'
        ), 403

    return app



app = create_app()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "1") == "1")

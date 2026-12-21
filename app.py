import csv, io, json, os, sqlite3
from functools import wraps
from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, abort, make_response, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
load_dotenv()
from config import Config
from models.database import init_app, get_db
from models.domain import is_passing_grade
from services.advising import AdvisingService
from services.advising_pdf import build_advising_pdf
from services.holidays import get_ph_holidays, HolidayServiceError
from services.scheduling import SchedulingService, WEEKDAYS


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config: app.config.update(test_config)
    init_app(app)

    @app.get('/health')
    def health_check():
        return jsonify(status='ok', service='CurricTrack')

    @app.context_processor
    def inject_user():
        return {"current_user": current_user(), "current_year": datetime.now().year}

    @app.template_filter("human_date")
    def human_date(value):
        if value is None or not str(value).strip():
            return "—"
        try:
            parsed = datetime.strptime(str(value), "%Y-%m-%d")
        except ValueError:
            return str(value)
        return f"{parsed.strftime('%B')} {parsed.day}, {parsed.year}"

    @app.template_filter("subject_color")
    def subject_color(value):
        palette=('#168bff','#10a8a1','#d6719c','#7a63d8','#dc7a31','#4a9a72')
        code=str(value or '')
        index=sum(ord(character) for character in code) % len(palette)
        return palette[index]

    @app.template_filter("time_minutes")
    def time_minutes(value):
        try:
            hour, minute=(int(part) for part in str(value).strip().split(':'))
            return hour*60+minute
        except (TypeError,ValueError):
            return 420

    @app.template_filter("meeting_top")
    def meeting_top(value):
        minutes=time_minutes(value)
        return max(0,(minutes-420)*1.0)

    @app.template_filter("meeting_height")
    def meeting_height(meeting):
        start=time_minutes(meeting["start_time"])
        end=time_minutes(meeting["end_time"])
        return max(30,(end-start)*1.0)

    def current_user():
        if not session.get("user_id"): return None
        row = get_db().execute("SELECT id,username,role,full_name,email,student_id FROM users WHERE id=?", (session["user_id"],)).fetchone()
        return dict(row) if row else None

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user():
                if request.path.startswith('/api/'): return jsonify(error="Authentication required"), 401
                flash("Please sign in to continue.", "warning"); return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    def roles_required(*roles):
        def decorator(view):
            @wraps(view)
            @login_required
            def wrapped(*args, **kwargs):
                if current_user()["role"] not in roles:
                    if request.path.startswith('/api/'): return jsonify(error="You do not have permission for this action"), 403
                    abort(403)
                return view(*args, **kwargs)
            return wrapped
        return decorator

    @app.get('/')
    def index():
        if current_user(): return redirect(url_for('dashboard'))
        return render_template('landing.html')

    @app.route('/login', methods=['GET','POST'])
    def login():
        if request.method == 'POST':
            username = request.form.get('username','').strip().lower()
            password = request.form.get('password','')
            user = get_db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            if user and check_password_hash(user['password_hash'], password):
                session.clear(); session['user_id'] = user['id']; flash('Welcome back!', 'success')
                return redirect(url_for('dashboard'))
            flash('Invalid username or password.', 'danger')
        return render_template('login.html')

    @app.post('/logout')
    @login_required
    def logout():
        session.clear(); flash('You have signed out.', 'success'); return redirect(url_for('index'))

    @app.route('/register', methods=['GET','POST'])
    def register():
        if request.method == 'POST':
            db = get_db(); username=request.form.get('username','').strip().lower(); name=request.form.get('full_name','').strip()
            email=request.form.get('email','').strip().lower(); password=request.form.get('password',''); student_id=request.form.get('student_id','').strip()
            if not all([username,name,email,password]) or len(password)<8:
                flash('Complete all fields. Password must contain at least 8 characters.', 'danger')
            elif db.execute('SELECT 1 FROM users WHERE username=? OR email=?',(username,email)).fetchone():
                flash('Username or email is already registered.', 'danger')
            else:
                try:
                    cur=db.execute("INSERT INTO users(username,password_hash,role,full_name,email,student_id) VALUES(?,?,?,?,?,?)",
                                   (username,generate_password_hash(password),'student',name,email,student_id or None))
                    if student_id:
                        db.execute("INSERT OR IGNORE INTO students(student_id,user_id,full_name) VALUES(?,?,?)",(student_id,cur.lastrowid,name))
                    db.commit(); session['user_id']=cur.lastrowid; flash('Student account created.', 'success'); return redirect(url_for('dashboard'))
                except Exception:
                    db.rollback(); flash('Unable to create account. Check your details.', 'danger')
        return render_template('register.html')

    @app.get('/dashboard')
    @login_required
    def dashboard():
        user=current_user(); db=get_db()
        if user['role']=='student':
            sid=user.get('student_id')
            if not sid: flash('Your account is not linked to a student record. Contact an adviser.', 'warning')
            result=AdvisingService().evaluate(sid) if sid and db.execute('SELECT 1 FROM students WHERE student_id=?',(sid,)).fetchone() else None
            load=AdvisingService().unit_load(sid) if result else None
            return render_template('student_dashboard.html', result=result, load=load, student_id=sid)
        counts={"students":db.execute('SELECT COUNT(*) FROM students').fetchone()[0],"subjects":db.execute('SELECT COUNT(*) FROM subjects').fetchone()[0],
                "enrollments":db.execute('SELECT COUNT(*) FROM enrollments').fetchone()[0],"users":db.execute('SELECT COUNT(*) FROM users').fetchone()[0]}
        page=max(request.args.get('page',1,type=int),1)
        per_page=10
        recent_total=db.execute('SELECT COUNT(*) FROM enrollments').fetchone()[0]
        recent_pages=max(1,(recent_total+per_page-1)//per_page)
        page=min(page,recent_pages)
        recent=db.execute(
            "SELECT id,student_id,subject_code,status,grade,term,imported_at FROM enrollments "
            "ORDER BY datetime(imported_at) DESC, id DESC LIMIT ? OFFSET ?",
            (per_page,(page-1)*per_page)
        ).fetchall()
        subjects=AdvisingService().get_subjects()
        curriculum_terms=[]
        for subject in subjects:
            year=int(subject.get('year_level') or 1); semester=int(subject.get('semester') or 1)
            key=(year,semester)
            group=next((item for item in curriculum_terms if (item['year_level'],item['semester'])==key),None)
            if group is None:
                year_name={1:'First',2:'Second',3:'Third',4:'Fourth'}.get(year,f'{year}th')
                semester_name={1:'First Semester',2:'Second Semester',3:'Summer'}.get(semester,'Semester')
                group={'year_level':year,'semester':semester,'label':f'{year_name} Year · {semester_name}','subjects':[],'units':0}
                curriculum_terms.append(group)
            group['subjects'].append(subject); group['units']+=float(subject.get('units') or 0)
        curriculum_years=sorted(
            {int(term['year_level']) for term in curriculum_terms}
            | (set(range(1,5)) if subjects else set())
        )
        if user['role']=='chair':
            counts['it_subjects']=sum(1 for item in subjects if (item.get('description') or '').lower()=='it')
            counts['gened_subjects']=sum(1 for item in subjects if 'general' in (item.get('description') or '').lower() or 'gen ed' in (item.get('description') or '').lower())
            return render_template('chair_dashboard.html',counts=counts,recent=recent,curriculum_terms=curriculum_terms,
                                   curriculum_years=curriculum_years,recent_page=page,recent_pages=recent_pages,recent_total=recent_total)
        student_page=max(request.args.get('student_page',1,type=int),1)
        student_total=db.execute('SELECT COUNT(*) FROM students').fetchone()[0]
        student_pages=max(1,(student_total+per_page-1)//per_page)
        student_page=min(student_page,student_pages)
        student_rows=db.execute(
            "SELECT s.student_id,s.full_name,s.program,s.year_level "
            "FROM students s LEFT JOIN users u ON u.id=s.user_id "
            "ORDER BY datetime(u.created_at) DESC, s.full_name COLLATE NOCASE ASC "
            "LIMIT ? OFFSET ?",(per_page,(student_page-1)*per_page)
        ).fetchall()
        student_summaries=[]
        service=AdvisingService()
        for student in student_rows:
            progress=service.evaluate(student['student_id'])
            student_summaries.append({'student':student,'completed':len(progress['completed']),'total':len(subjects),'eligible':len(progress['eligible'])})
        return render_template('adviser_dashboard.html',counts=counts,recent=recent,student_summaries=student_summaries,
                               student_page=student_page,student_pages=student_pages,student_total=student_total,
                               recent_page=page,recent_pages=recent_pages,recent_total=recent_total)

    @app.get('/api/dashboard/grade-records')
    @roles_required('chair')
    def api_dashboard_grade_records():
        db=get_db()
        per_page=10
        total=db.execute('SELECT COUNT(*) FROM enrollments').fetchone()[0]
        total_pages=max(1,(total+per_page-1)//per_page)
        page=max(request.args.get('page',1,type=int),1)
        page=min(page,total_pages)
        rows=db.execute(
            "SELECT student_id,subject_code,status,grade,term,imported_at FROM enrollments "
            "ORDER BY datetime(imported_at) DESC, id DESC LIMIT ? OFFSET ?",
            (per_page,(page-1)*per_page)
        ).fetchall()
        return jsonify(
            records=[dict(row) for row in rows],
            page=page,
            total_pages=total_pages,
            total_records=total,
        )

    @app.get('/students')
    @roles_required('adviser','chair')
    def students():
        db=get_db()
        search=request.args.get('search','').strip()
        selected_program=request.args.get('program','')
        selected_year=request.args.get('year_level','')
        page=max(request.args.get('page',1,type=int),1)
        per_page=10
        programs=[row['program'] for row in db.execute(
            "SELECT DISTINCT program FROM students WHERE TRIM(program)<>'' ORDER BY program COLLATE NOCASE"
        ).fetchall()]
        if selected_program not in programs:
            selected_program=''
        if selected_year not in {'1','2','3','4'}:
            selected_year=''

        conditions=[]
        params=[]
        if selected_program:
            conditions.append('program=?')
            params.append(selected_program)
        if selected_year:
            conditions.append('year_level=?')
            params.append(int(selected_year))
        if search:
            conditions.append('(student_id LIKE ? OR full_name LIKE ?)')
            like=f'%{search}%'
            params.extend([like,like])
        query='SELECT student_id,full_name,program,year_level FROM students'
        if conditions:
            query+=' WHERE '+' AND '.join(conditions)
        total=db.execute('SELECT COUNT(*) FROM students'+(query[query.find(' WHERE '):] if ' WHERE ' in query else ''),params).fetchone()[0]
        total_pages=max(1,(total+per_page-1)//per_page)
        page=min(page,total_pages)
        rows=db.execute(query+' ORDER BY full_name COLLATE NOCASE, student_id LIMIT ? OFFSET ?',params+[per_page,(page-1)*per_page]).fetchall()
        return render_template(
            'students.html',
            students=rows,
            student_total=total,
            student_page=page,
            student_pages=total_pages,
            search=search,
            programs=programs,
            selected_program=selected_program,
            selected_year=selected_year,
        )

    @app.get('/students/<student_id>')
    @roles_required('adviser','chair')
    def student_detail(student_id):
        db=get_db(); student=db.execute('SELECT * FROM students WHERE student_id=?',(student_id,)).fetchone()
        if not student: abort(404)
        service=AdvisingService(); result=service.evaluate(student_id); load=service.unit_load(student_id)
        history=service.get_enrollments(student_id)
        return render_template('student_detail.html',student=student,result=result,load=load,history=history)

    @app.get('/curriculum')
    @login_required
    def curriculum():
        subjects=AdvisingService().get_subjects()
        return render_template('curriculum.html',subjects=subjects)

    @app.route('/subjects/new', methods=['GET','POST'])
    @roles_required('chair')
    def subject_new():
        if request.method=='POST':
            code=request.form.get('subject_code','').strip().upper(); title=request.form.get('title','').strip()
            try:
                units=float(request.form.get('units','0')); year=int(request.form.get('year_level','1')); sem=int(request.form.get('semester','1'))
                if not code or not title or units<=0 or year<1 or sem not in (1,2,3): raise ValueError
                db=get_db(); db.execute('INSERT INTO subjects(subject_code,title,units,year_level,semester,description) VALUES(?,?,?,?,?,?)',(code,title,units,year,sem,request.form.get('description','').strip()))
                for pre in request.form.get('prerequisites','').replace(';',',').split(','):
                    pre=pre.strip().upper()
                    if pre: db.execute('INSERT INTO prerequisites(subject_code,prerequisite_code) VALUES(?,?)',(code,pre))
                db.commit(); flash('Subject created.', 'success'); return redirect(url_for('curriculum'))
            except (ValueError, Exception) as exc:
                get_db().rollback(); flash(f'Unable to save subject. Check the code, units, semester and prerequisite codes. ({exc})','danger')
        return render_template('subject_form.html')

    @app.route('/subjects/<subject_code>/edit', methods=['GET','POST'])
    @roles_required('chair')
    def subject_edit(subject_code):
        db=get_db()
        row=db.execute('SELECT * FROM subjects WHERE subject_code=?',(subject_code,)).fetchone()
        if not row: abort(404)
        subject=dict(row)
        subject['prerequisites']=[r['prerequisite_code'] for r in db.execute(
            'SELECT prerequisite_code FROM prerequisites WHERE subject_code=?',(subject_code,)).fetchall()]
        if request.method=='POST':
            title=request.form.get('title','').strip()
            prerequisites=[]
            try:
                units=float(request.form.get('units','0')); year=int(request.form.get('year_level','1')); sem=int(request.form.get('semester','1'))
                category=request.form.get('description','').strip()
                if not title or units<=0 or year<1 or sem not in (1,2,3): raise ValueError('Enter a title, positive units, valid year and semester.')
                prerequisites=[v.strip().upper() for v in request.form.get('prerequisites','').replace(';',',').split(',') if v.strip()]
                if subject_code in prerequisites: raise ValueError('A subject cannot be its own prerequisite.')
                db.execute('UPDATE subjects SET title=?,units=?,year_level=?,semester=?,description=? WHERE subject_code=?',
                           (title,units,year,sem,category,subject_code))
                db.execute('DELETE FROM prerequisites WHERE subject_code=?',(subject_code,))
                for prerequisite in prerequisites:
                    db.execute('INSERT INTO prerequisites(subject_code,prerequisite_code) VALUES(?,?)',(subject_code,prerequisite))
                db.commit(); flash('Subject updated successfully.','success'); return redirect(url_for('curriculum'))
            except Exception as exc:
                db.rollback(); flash(f'Unable to update subject. Check prerequisite codes and entered values. ({exc})','danger')
                subject.update(dict(title=title,units=request.form.get('units'),year_level=request.form.get('year_level'),
                                    semester=request.form.get('semester'),description=request.form.get('description'),prerequisites=prerequisites))
        return render_template('subject_form.html',subject=subject,editing=True)

    @app.post('/subjects/<subject_code>/delete')
    @roles_required('chair')
    def subject_delete(subject_code):
        db=get_db()
        if not db.execute('SELECT 1 FROM subjects WHERE subject_code=?',(subject_code,)).fetchone(): abort(404)
        has_records=db.execute('SELECT 1 FROM enrollments WHERE subject_code=? LIMIT 1',(subject_code,)).fetchone()
        is_prerequisite=db.execute('SELECT 1 FROM prerequisites WHERE prerequisite_code=? LIMIT 1',(subject_code,)).fetchone()
        if has_records or is_prerequisite:
            flash('This subject cannot be deleted because it is used by student academic records or as another subject prerequisite.','danger')
        else:
            try:
                db.execute('DELETE FROM subjects WHERE subject_code=?',(subject_code,)); db.commit()
                flash('Subject deleted.','success')
            except Exception:
                db.rollback(); flash('Unable to delete this subject. Review its curriculum references first.','danger')
        return redirect(url_for('curriculum'))

    @app.route('/imports/grades', methods=['GET','POST'])
    @roles_required('adviser')
    def import_grades():
        if request.method=='POST':
            upload=request.files.get('file')
            if not upload or not upload.filename.lower().endswith('.csv'):
                flash('Choose a CSV file.', 'danger')
            else:
                from pipeline.run import run_pipeline
                import tempfile
                raw=upload.read().decode('utf-8-sig')
                with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',newline='',suffix='.csv',delete=False) as tmp:
                    tmp.write(raw); path=tmp.name
                outcome=run_pipeline(path); os.unlink(path)
                if outcome['status']=='done':
                    imported=outcome['result']['imported']; rejected=outcome['result']['rejected']
                    flash(f'Import completed: {imported} records saved; {len(rejected)} row(s) rejected.', 'success')
                    if rejected: session['import_rejections']=rejected
                else: flash('Import failed. Review the pipeline logs.', 'danger')
                return redirect(url_for('import_grades'))
        return render_template('import_grades.html', rejections=session.pop('import_rejections', []))

    @app.get('/advising/<student_id>/print')
    @roles_required('adviser','chair')
    def print_advising(student_id):
        db=get_db(); student=db.execute('SELECT * FROM students WHERE student_id=?',(student_id,)).fetchone()
        if not student: abort(404)
        service=AdvisingService(); result=service.evaluate(student_id); load=service.unit_load(student_id)
        sheet_id,payload=service.save_advising_sheet(student_id,current_user()['id'])
        history=service.get_enrollments(student_id)
        return render_template('advising_print.html',student=student,result=result,load=load,history=history,sheet_id=sheet_id,now=datetime.now())

    @app.get('/advising/<student_id>/pdf')
    @roles_required('adviser','chair')
    def download_advising_pdf(student_id):
        student=get_db().execute('SELECT * FROM students WHERE student_id=?',(student_id,)).fetchone()
        if not student: abort(404)
        service=AdvisingService()
        result=service.evaluate(student_id)
        load=service.unit_load(student_id)
        history=service.get_enrollments(student_id)
        pdf=build_advising_pdf(student,result,load,history,datetime.now())
        student_id_filename=secure_filename(student['student_id']) or 'student'
        return send_file(
            pdf,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'Student_Academic_Record_{student_id_filename}.pdf',
        )

    @app.get('/pipeline')
    @roles_required('adviser','chair')
    def pipeline_page():
        db=get_db(); run=db.execute('SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 1').fetchone()
        logs=db.execute('SELECT * FROM pipeline_stage_logs WHERE run_id=? ORDER BY id',(run['id'],)).fetchall() if run else []
        return render_template('pipeline.html',run=run,logs=logs)

    @app.post('/pipeline/run')
    @roles_required('chair')
    def pipeline_execute():
        from pipeline.run import run_pipeline
        result=run_pipeline(); flash(f"Pipeline {result['status']}: run #{result['run_id']}", 'success' if result['status']=='done' else 'danger')
        return redirect(url_for('pipeline_page'))

    def _selected_week():
        value=request.args.get('week','')
        try:
            start=datetime.strptime(value,'%Y-%m-%d').date()
        except (TypeError,ValueError):
            start=datetime.now().date()
        return start-timedelta(days=start.weekday())

    @app.route('/academic-scheduling', methods=['GET','POST'])
    @app.route('/academic-schedule', methods=['GET','POST'])
    @roles_required('adviser','chair')
    def academic_scheduling():
        if current_user()['role']=='chair':
            return redirect(url_for('student_schedule_management'))
        return redirect(url_for('students'))
        db=get_db(); service=SchedulingService(db)
        if request.method=='POST':
            if current_user()['role']!='chair':
                abort(403)
            action=request.form.get('action','')
            try:
                if action=='create_term':
                    service.create_term(
                        request.form.get('academic_year','').strip(),
                        request.form.get('semester','').strip(),
                        request.form.get('start_date','').strip(),
                        request.form.get('end_date','').strip(),
                        current_user()['id'],
                        request.form.get('status','active'),
                    )
                    flash('Academic term created.', 'success')
                elif action=='update_term':
                    service.update_term(
                        int(request.form.get('term_id')),
                        request.form.get('academic_year','').strip(),
                        request.form.get('semester','').strip(),
                        request.form.get('start_date','').strip(),
                        request.form.get('end_date','').strip(),
                        request.form.get('status','active'),
                    )
                    flash('Academic term updated.', 'success')
                elif action=='create_offering':
                    service.create_offering(
                        int(request.form.get('term_id')),
                        request.form.get('subject_code','').strip().upper(),
                        request.form.get('color','#168bff').strip(),
                        request.form.get('status','draft'),
                    )
                    flash('Subject offering created.', 'success')
                elif action=='create_section':
                    service.create_section(
                        int(request.form.get('offering_id')),
                        request.form.get('section_code',''),
                    )
                    flash('Class section created.', 'success')
                elif action=='update_section':
                    service.update_section(
                        int(request.form.get('section_id')),
                        request.form.get('section_code',''),
                        request.form.get('status','draft'),
                    )
                    flash('Class section updated.', 'success')
                elif action=='delete_section':
                    service.delete_section(int(request.form.get('section_id')))
                    flash('Class section deleted.', 'success')
                elif action=='publish_section':
                    service.publish_section(int(request.form.get('section_id')))
                    flash('Class section published.', 'success')
                elif action=='update_offering':
                    offering_id=int(request.form.get('offering_id'))
                    status=request.form.get('status','draft')
                    db.execute(
                        "UPDATE subject_offerings SET color=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (request.form.get('color','#168bff').strip(), offering_id),
                    )
                    if status=='published':
                        service.publish_offering(offering_id)
                    else:
                        db.execute(
                            "UPDATE subject_offerings SET color=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                            (request.form.get('color','#168bff').strip(), status, offering_id),
                        )
                        db.commit()
                    flash('Subject offering updated.', 'success')
                elif action=='publish_offering':
                    service.publish_offering(int(request.form.get('offering_id')))
                    flash('Subject offering published.', 'success')
                elif action=='create_meeting':
                    service.create_meeting(
                        int(request.form.get('section_id')),
                        request.form.get('day_of_week',''),
                        request.form.get('start_time',''),
                        request.form.get('end_time',''),
                        request.form.get('room',''),
                    )
                    flash('Recurring meeting added.', 'success')
                elif action=='update_meeting':
                    service.update_meeting(
                        int(request.form.get('meeting_id')),
                        request.form.get('day_of_week',''),
                        request.form.get('start_time',''),
                        request.form.get('end_time',''),
                        request.form.get('room',''),
                    )
                    flash('Recurring meeting updated.', 'success')
                elif action=='delete_meeting':
                    service.delete_meeting(int(request.form.get('meeting_id')))
                    flash('Recurring meeting deleted.', 'success')
            except (ValueError, sqlite3.IntegrityError) as exc:
                flash(str(exc), 'danger')
                db.rollback()
        terms=service.repository.list_terms()
        term_id=request.args.get('term_id',type=int)
        if term_id is None and request.method=='POST':
            term_id=request.form.get('term_id',type=int)
        if term_id is None and terms:
            term_id=int(terms[0]['id'])
        selected_term=service.repository.get_term(term_id) if term_id else None
        offerings=service.repository.list_offerings(term_id) if term_id else []
        sections=service.repository.list_sections(term_id=term_id) if term_id else []
        meetings=service.repository.list_meetings(term_id=term_id) if term_id else []
        section_status={}
        section_students={}
        for section in sections:
            section_status[section['id']]=service.section_hour_status(section['id'])
            section_students[section['id']]=service.repository.list_section_students(section['id'])
        subjects=db.execute(
            "SELECT subject_code,title,units,year_level,semester,description "
            "FROM subjects ORDER BY subject_code"
        ).fetchall()
        week_start=_selected_week()
        week_end=week_start+timedelta(days=6)
        return render_template('academic_scheduling.html',terms=terms,selected_term=selected_term,
                               offerings=offerings,sections=sections,meetings=meetings,subjects=subjects,
                               section_status=section_status,section_students=section_students,
                               weekdays=WEEKDAYS,
                               week_start=week_start,week_end=week_end)

    @app.route('/student-schedule-management', methods=['GET','POST'])
    @roles_required('chair')
    def student_schedule_management():
        db=get_db(); service=SchedulingService(db)
        search=request.args.get('search','').strip()
        student_id=request.args.get('student_id','').strip()
        term_id=request.args.get('term_id',type=int)
        terms=service.repository.list_terms()
        if term_id is None and terms:
            term_id=int(terms[0]['id'])
        if request.method=='POST':
            action=request.form.get('action','')
            if action=='create_term':
                try:
                    new_term_id=service.create_term(
                        request.form.get('academic_year','').strip(),
                        request.form.get('semester','').strip(),
                        request.form.get('start_date','').strip(),
                        request.form.get('end_date','').strip(),
                        current_user()['id'],
                        request.form.get('status','draft'),
                    )
                    flash('Academic term created. You can now add subject offerings and schedules.', 'success')
                    return redirect(url_for('student_schedule_management', term_id=new_term_id))
                except (ValueError, sqlite3.IntegrityError) as exc:
                    db.rollback()
                    flash(str(exc), 'danger')
            elif action=='update_term':
                try:
                    edit_term_id=int(request.form.get('term_id'))
                    service.update_term(
                        edit_term_id,
                        request.form.get('academic_year','').strip(),
                        request.form.get('semester','').strip(),
                        request.form.get('start_date','').strip(),
                        request.form.get('end_date','').strip(),
                        request.form.get('status','draft'),
                    )
                    flash('Academic term updated successfully.', 'success')
                    return redirect(url_for('student_schedule_management', term_id=edit_term_id))
                except (ValueError, sqlite3.IntegrityError) as exc:
                    db.rollback()
                    flash(str(exc), 'danger')
            elif action=='delete_term':
                try:
                    delete_term_id=int(request.form.get('term_id'))
                    service.delete_term(delete_term_id)
                    flash('Academic term deleted successfully.', 'success')
                    terms=service.repository.list_terms()
                    next_term_id=int(terms[0]['id']) if terms else None
                    return redirect(url_for('student_schedule_management', term_id=next_term_id))
                except (ValueError, sqlite3.IntegrityError) as exc:
                    db.rollback()
                    flash(str(exc), 'danger')
            else:
                student_id=request.form.get('student_id','').strip()
                try:
                    term_id=int(request.form.get('term_id'))
                    term=service.repository.get_term(term_id)
                    if not term:
                        raise ValueError("Academic term not found")
                    schedule_id=service.ensure_student_schedule(
                        student_id,term['academic_year'],term['semester'],current_user()['id']
                    )
                    if action=='create_meeting':
                        service.create_student_meeting(
                            schedule_id,
                            request.form.get('subject_code','').strip().upper(),
                            request.form.get('day_of_week',''),
                            request.form.get('start_time',''),
                            request.form.get('end_time',''),
                            request.form.get('room',''),
                            request.form.get('class_type','LEC'),
                            request.form.get('instructor',''),
                            request.form.get('subject_color','#168bff'),
                        )
                        flash('Meeting added to the student timetable.', 'success')
                    elif action=='update_meeting':
                        service.update_student_meeting(
                            int(request.form.get('meeting_id')),
                            request.form.get('subject_code','').strip().upper(),
                            request.form.get('day_of_week',''),
                            request.form.get('start_time',''),
                            request.form.get('end_time',''),
                            request.form.get('room',''),
                            request.form.get('class_type','LEC'),
                            request.form.get('instructor',''),
                            request.form.get('subject_color'),
                        )
                        flash('Meeting updated.', 'success')
                    elif action=='delete_meeting':
                        service.delete_student_meeting(int(request.form.get('meeting_id')))
                        flash('Meeting deleted.', 'success')
                    elif action=='update_subject_color':
                        service.update_subject_color(
                            schedule_id,
                            request.form.get('subject_code','').strip().upper(),
                            request.form.get('subject_color','#168bff'),
                        )
                        flash('Subject color updated.', 'success')
                    elif action=='publish':
                        service.publish_student_schedule(schedule_id,term_id)
                        flash('Student timetable published.', 'success')
                    else:
                        service.save_student_schedule_draft(schedule_id)
                        flash('Student timetable saved as draft.', 'success')
                except (ValueError, sqlite3.IntegrityError) as exc:
                    db.rollback(); flash(str(exc),'danger')
        students=db.execute(
            "SELECT student_id,full_name,program,year_level FROM students "
            "WHERE student_id LIKE ? OR full_name LIKE ? ORDER BY full_name",
            (f'%{search}%',f'%{search}%'),
        ).fetchall() if search else db.execute(
            "SELECT student_id,full_name,program,year_level FROM students ORDER BY full_name"
        ).fetchall()
        student=db.execute("SELECT * FROM students WHERE student_id=?",(student_id,)).fetchone() if student_id else None
        eligible_subjects=[]
        schedule=None
        meetings=[]
        hour_status={}
        conflicts=[]
        subject_colors={}
        if student:
            term=service.repository.get_term(term_id) if term_id else None
            eligible_subjects=service.latest_eligible_subjects(student_id,term_id)
            if term:
                schedule_id=service.ensure_student_schedule(
                    student_id,term['academic_year'],term['semester'],current_user()['id']
                )
                schedule=db.execute(
                    "SELECT * FROM student_schedules WHERE id=?", (schedule_id,)
                ).fetchone()
                meetings=service.repository.list_student_schedule_meetings(schedule_id=schedule_id)
                hour_status=service.student_schedule_hour_status(schedule_id)
                conflicts=service.student_schedule_conflicts(schedule_id)
                subject_colors=service.repository.list_schedule_subject_colors(schedule_id)
        return render_template('student_schedule_management.html',terms=terms,term_id=term_id,
                               students=students,student=student,search=search,
                               eligible_subjects=eligible_subjects,schedule=schedule,
                               meetings=meetings,hour_status=hour_status,
                               conflicts=conflicts,subject_colors=subject_colors,
                               weekdays=WEEKDAYS)

    @app.post('/api/scheduling/assignments')
    @roles_required('chair')
    def api_schedule_assignment_create():
        data=request.get_json(silent=True) or {}
        try:
            section_id=int(data.get('section_id'))
            student_id=str(data.get('student_id','')).strip()
            service=SchedulingService(get_db())
            assignment_id=service.assign_student_to_section(student_id,section_id,current_user()['id'])
            return jsonify(data={'id':assignment_id}),201
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.delete('/api/scheduling/assignments')
    @roles_required('chair')
    def api_schedule_assignment_delete():
        data=request.get_json(silent=True) or {}
        try:
            service=SchedulingService(get_db())
            service.remove_section_assignment(str(data.get('student_id','')).strip(),int(data.get('section_id')))
            return jsonify(data={'removed':True}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.post('/api/scheduling/student-meetings')
    @roles_required('chair')
    def api_create_student_meeting():
        data=request.get_json(silent=True) or {}
        try:
            meeting_id=SchedulingService(get_db()).create_student_meeting(
                int(data.get('schedule_id')),
                str(data.get('subject_code','')).strip().upper(),
                str(data.get('day_of_week','')),
                str(data.get('start_time','')),
                str(data.get('end_time','')),
                str(data.get('room','')),
                str(data.get('class_type','LEC')),
                str(data.get('instructor','')),
                str(data.get('subject_color','#168bff')),
            )
            return jsonify(data={'id':meeting_id}),201
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.put('/api/scheduling/student-meetings/<int:meeting_id>')
    @roles_required('chair')
    def api_update_student_meeting(meeting_id):
        data=request.get_json(silent=True) or {}
        try:
            SchedulingService(get_db()).update_student_meeting(
                meeting_id,
                str(data.get('subject_code','')).strip().upper(),
                str(data.get('day_of_week','')),
                str(data.get('start_time','')),
                str(data.get('end_time','')),
                str(data.get('room','')),
                str(data.get('class_type','LEC')),
                str(data.get('instructor','')),
                data.get('subject_color'),
            )
            return jsonify(data={'id':meeting_id}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.delete('/api/scheduling/student-meetings/<int:meeting_id>')
    @roles_required('chair')
    def api_delete_student_meeting(meeting_id):
        try:
            SchedulingService(get_db()).delete_student_meeting(meeting_id)
            return jsonify(data={'removed':True}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.get('/schedule')
    @roles_required('student')
    def student_schedule():
        user=current_user(); student_id=user.get('student_id')
        if not student_id:
            flash('Your account is not linked to a student record.', 'warning')
            return render_template('schedule_calendar.html',terms=[],term=None,meetings=[],
                                   assignments=[],weekdays=WEEKDAYS,student=None)
        db=get_db(); service=SchedulingService(db)
        terms=service.repository.list_terms()
        term_id=request.args.get('term_id',type=int)
        if term_id is None:
            term_id=int(terms[0]['id']) if terms else None
        term=service.repository.get_term(term_id) if term_id else None
        meetings=[]
        schedule=None
        assignments=[]
        if term:
            schedule=db.execute(
                "SELECT * FROM student_schedules "
                "WHERE student_id=? AND academic_year=? AND semester=? AND status='published'",
                (student_id,term['academic_year'],term['semester']),
            ).fetchone()
            if schedule:
                meetings=service.repository.list_student_schedule_meetings(
                    schedule_id=schedule['id']
                )
                assignments=sorted(
                    {row['subject_code']:dict(row) for row in meetings}.values(),
                    key=lambda row:row['subject_code'],
                )
        student=db.execute("SELECT * FROM students WHERE student_id=?",(student_id,)).fetchone()
        return render_template('schedule_calendar.html',terms=terms,term=term,meetings=meetings,
                               assignments=assignments,weekdays=WEEKDAYS,student=student,
                               schedule=schedule,read_only=True)

    @app.get('/students/<student_id>/schedule')
    @roles_required('adviser','chair')
    def adviser_student_schedule(student_id):
        db=get_db()
        student=db.execute("SELECT * FROM students WHERE student_id=?",(student_id,)).fetchone()
        if not student:
            abort(404)
        service=SchedulingService(db); terms=service.repository.list_terms()
        term_id=request.args.get('term_id',type=int)
        if term_id is None:
            term_id=int(terms[0]['id']) if terms else None
        term=service.repository.get_term(term_id) if term_id else None
        meetings=[]
        schedule=None
        assignments=[]
        conflicts=[]
        if term:
            schedule=db.execute(
                "SELECT * FROM student_schedules "
                "WHERE student_id=? AND academic_year=? AND semester=? AND status='published'",
                (student_id,term['academic_year'],term['semester']),
            ).fetchone()
            if schedule:
                meetings=service.repository.list_student_schedule_meetings(schedule_id=schedule['id'])
                assignments=sorted(
                    {row['subject_code']:dict(row) for row in meetings}.values(),
                    key=lambda row:row['subject_code'],
                )
                conflicts=service.student_schedule_conflicts(schedule['id'])
        return render_template('schedule_calendar.html',terms=terms,term=term,meetings=meetings,
                               assignments=assignments,weekdays=WEEKDAYS,student=student,
                               schedule=schedule,conflicts=conflicts,read_only=True)

    @app.get('/api/scheduling/terms')
    @roles_required('adviser','chair','student')
    def api_scheduling_terms():
        return jsonify(data=[dict(row) for row in SchedulingService(get_db()).repository.list_terms()])

    @app.post('/api/scheduling/terms')
    @roles_required('chair')
    def api_scheduling_term_create():
        data=request.get_json(silent=True) or {}
        try:
            term_id=SchedulingService(get_db()).create_term(
                str(data.get('academic_year','')).strip(),
                str(data.get('semester','')).strip(),
                str(data.get('start_date','')).strip(),
                str(data.get('end_date','')).strip(),
                current_user()['id'],
                str(data.get('status','active')),
            )
            return jsonify(data={'id':term_id}),201
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.put('/api/scheduling/terms/<int:term_id>')
    @roles_required('chair')
    def api_scheduling_term_update(term_id):
        data=request.get_json(silent=True) or {}
        try:
            SchedulingService(get_db()).update_term(
                term_id,
                data.get('academic_year'),
                data.get('semester'),
                data.get('start_date'),
                data.get('end_date'),
                data.get('status'),
            )
            return jsonify(data={'id':term_id}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.post('/api/scheduling/offerings')
    @roles_required('chair')
    def api_scheduling_offering_create():
        data=request.get_json(silent=True) or {}
        try:
            offering_id=SchedulingService(get_db()).create_offering(
                int(data.get('term_id')),
                str(data.get('subject_code','')).strip().upper(),
                str(data.get('color','#168bff')),
                str(data.get('status','draft')),
            )
            return jsonify(data={'id':offering_id}),201
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.post('/api/scheduling/sections')
    @roles_required('chair')
    def api_scheduling_section_create():
        data=request.get_json(silent=True) or {}
        try:
            section_id=SchedulingService(get_db()).create_section(
                int(data.get('offering_id')),
                str(data.get('section_code','')),
            )
            return jsonify(data={'id':section_id}),201
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.put('/api/scheduling/sections/<int:section_id>')
    @roles_required('chair')
    def api_scheduling_section_update(section_id):
        data=request.get_json(silent=True) or {}
        try:
            SchedulingService(get_db()).update_section(
                section_id,
                str(data.get('section_code','')),
                str(data.get('status','draft')),
            )
            return jsonify(data={'id':section_id}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.delete('/api/scheduling/sections/<int:section_id>')
    @roles_required('chair')
    def api_scheduling_section_delete(section_id):
        try:
            SchedulingService(get_db()).delete_section(section_id)
            return jsonify(data={'removed':True}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.post('/api/scheduling/meetings')
    @roles_required('chair')
    def api_scheduling_meeting_create():
        data=request.get_json(silent=True) or {}
        try:
            meeting_id=SchedulingService(get_db()).create_meeting(
                int(data.get('section_id')),
                str(data.get('day_of_week','')),
                str(data.get('start_time','')),
                str(data.get('end_time','')),
                str(data.get('room','')),
            )
            return jsonify(data={'id':meeting_id}),201
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.put('/api/scheduling/meetings/<int:meeting_id>')
    @roles_required('chair')
    def api_scheduling_meeting_update(meeting_id):
        data=request.get_json(silent=True) or {}
        try:
            SchedulingService(get_db()).update_meeting(
                meeting_id,
                str(data.get('day_of_week','')),
                str(data.get('start_time','')),
                str(data.get('end_time','')),
                str(data.get('room','')),
            )
            return jsonify(data={'id':meeting_id}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.delete('/api/scheduling/meetings/<int:meeting_id>')
    @roles_required('chair')
    def api_scheduling_meeting_delete(meeting_id):
        try:
            SchedulingService(get_db()).delete_meeting(meeting_id)
            return jsonify(data={'removed':True}),200
        except (ValueError, sqlite3.IntegrityError) as exc:
            get_db().rollback()
            return jsonify(error=str(exc)),400

    @app.get('/calendar')
    @login_required
    def calendar():
        year=request.args.get('year',str(datetime.now().year))
        try: holidays=get_ph_holidays(int(year)); error=None
        except (HolidayServiceError,ValueError): holidays=[]; error='Holiday calendar is currently unavailable. You can still use the advising system.'
        return render_template('calendar.html',holidays=holidays,year=year,error=error)

    @app.get('/architecture')
    def architecture(): return render_template('architecture.html')

    @app.get('/compare')
    def compare(): return render_template('compare.html')

    @app.get('/api/scheduling/students/<student_id>/schedule')
    @roles_required('student','adviser','chair')
    def api_student_schedule(student_id):
        user=current_user()
        if user['role']=='student' and user.get('student_id')!=student_id:
            return jsonify(error='You can only view your own schedule'),403
        db=get_db()
        if not db.execute('SELECT 1 FROM students WHERE student_id=?',(student_id,)).fetchone():
            return jsonify(error='Student not found'),404
        term_id=request.args.get('term_id',type=int)
        service=SchedulingService(db)
        term=service.repository.get_term(term_id) if term_id else None
        schedule=None
        meetings=[]
        assignments=[]
        if term:
            schedule=db.execute(
                "SELECT * FROM student_schedules "
                "WHERE student_id=? AND academic_year=? AND semester=? AND status='published'",
                (student_id,term['academic_year'],term['semester']),
            ).fetchone()
            if schedule:
                meetings=[dict(row) for row in service.repository.list_student_schedule_meetings(
                    schedule_id=schedule['id']
                )]
                assignments=sorted(
                    {row['subject_code']:dict(row) for row in meetings}.values(),
                    key=lambda row:row['subject_code'],
                )
        return jsonify(data={
            'student_id':student_id,
            'assignments':[dict(row) for row in assignments],
            'meetings':meetings,
        })

    # REST API: all write endpoints validate payloads and return a consistent JSON error shape.
    @app.get('/api/subjects')
    @login_required
    def api_subjects(): return jsonify(data=AdvisingService().get_subjects())

    @app.post('/api/subjects')
    @roles_required('chair')
    def api_subject_create():
        data=request.get_json(silent=True) or {}
        try:
            code=str(data.get('subject_code','')).strip().upper(); title=str(data.get('title','')).strip()
            units=float(data.get('units',0)); year=int(data.get('year_level',1)); sem=int(data.get('semester',1))
            if not code or not title or units<=0 or year<1 or sem not in (1,2,3): raise ValueError('Valid subject_code, title, units, year_level and semester are required')
            db=get_db(); db.execute('INSERT INTO subjects(subject_code,title,units,year_level,semester) VALUES(?,?,?,?,?)',(code,title,units,year,sem)); db.commit()
            return jsonify(data={"subject_code":code,"title":title,"units":units}),201
        except ValueError as exc: return jsonify(error=str(exc)),400
        except Exception: get_db().rollback(); return jsonify(error='Subject code already exists or data violates a database rule'),409

    @app.put('/api/subjects/<subject_code>')
    @roles_required('chair')
    def api_subject_update(subject_code):
        data=request.get_json(silent=True) or {}
        try:
            title=str(data.get('title','')).strip(); units=float(data.get('units',0)); year=int(data.get('year_level',1)); sem=int(data.get('semester',1))
            if not title or units<=0 or year<1 or sem not in (1,2,3): raise ValueError('Valid title, positive units, year_level and semester are required')
            db=get_db(); cur=db.execute('UPDATE subjects SET title=?,units=?,year_level=?,semester=? WHERE subject_code=?',(title,units,year,sem,subject_code))
            if cur.rowcount==0: return jsonify(error='Subject not found'),404
            db.commit(); return jsonify(data={'subject_code':subject_code,'title':title,'units':units,'year_level':year,'semester':sem}),200
        except ValueError as exc: return jsonify(error=str(exc)),400

    @app.delete('/api/subjects/<subject_code>')
    @roles_required('chair')
    def api_subject_delete(subject_code):
        db=get_db()
        if not db.execute('SELECT 1 FROM subjects WHERE subject_code=?',(subject_code,)).fetchone(): return jsonify(error='Subject not found'),404
        try:
            db.execute('DELETE FROM subjects WHERE subject_code=?',(subject_code,)); db.commit(); return '',204
        except Exception:
            db.rollback(); return jsonify(error='Subject cannot be deleted while referenced by academic records'),409

    @app.get('/api/students')
    @roles_required('adviser','chair')
    def api_students():
        rows=get_db().execute('SELECT student_id,full_name,program,year_level FROM students ORDER BY full_name').fetchall()
        return jsonify(data=[dict(row) for row in rows])

    @app.get('/api/students/<student_id>/advising')
    @roles_required('student','adviser','chair')
    def api_advising(student_id):
        user=current_user()
        if user['role']=='student' and user.get('student_id')!=student_id: return jsonify(error='You can only view your own advising record'),403
        if not get_db().execute('SELECT 1 FROM students WHERE student_id=?',(student_id,)).fetchone(): return jsonify(error='Student not found'),404
        result=AdvisingService().evaluate(student_id); load=AdvisingService().unit_load(student_id)
        return jsonify(data={"student_id":student_id,"completed":sorted(result['completed']),"remaining":sorted(result['remaining']),
            "eligible":[s['subject_code'] for s in result['eligible']],"unit_load":load})

    @app.get('/api/pipeline/latest')
    @roles_required('adviser','chair')
    def api_pipeline_latest():
        db=get_db(); run=db.execute('SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 1').fetchone()
        if not run: return jsonify(data=None)
        logs=db.execute('SELECT stage,status,records_in,records_out,duration_ms,message FROM pipeline_stage_logs WHERE run_id=?',(run['id'],)).fetchall()
        return jsonify(data={"run":dict(run),"stages":[dict(r) for r in logs]})

    @app.errorhandler(404)
    def not_found(_):
        if request.path.startswith('/api/'): return jsonify(error='Resource not found'),404
        return render_template('error.html',code=404,message='The page you requested could not be found.'),404
    @app.errorhandler(403)
    def forbidden(_):
        if request.path.startswith('/api/'): return jsonify(error='Forbidden'),403
        return render_template('error.html',code=403,message='You do not have permission to view this page.'),403
    return app

app=create_app()
if __name__=='__main__': app.run(debug=os.getenv('FLASK_DEBUG','1')=='1')

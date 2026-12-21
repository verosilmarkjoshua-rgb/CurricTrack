import tempfile, unittest
from unittest.mock import patch
from werkzeug.security import generate_password_hash
from app import create_app

class TestApiEndpoints(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.app=create_app({'TESTING':True,'SECRET_KEY':'test','DATABASE_PATH':self.tmp.name+'/test.db'})
  self.client=self.app.test_client()
  with self.app.app_context():
   from models.database import get_db
   db=get_db(); db.execute("INSERT INTO users(username,password_hash,role,full_name,email) VALUES(?,?,?,?,?)",('chair',generate_password_hash('password123'),'chair','Chair','chair@test.local'))
   db.execute("INSERT INTO users(username,password_hash,role,full_name,email,student_id) VALUES(?,?,?,?,?,?)",('student',generate_password_hash('password123'),'student','Student','student@test.local','S1'))
   db.execute("INSERT INTO users(username,password_hash,role,full_name,email) VALUES(?,?,?,?,?)",('adviser',generate_password_hash('password123'),'adviser','Adviser','adviser@test.local'))
   db.execute("INSERT INTO students(student_id,full_name) VALUES(?,?)",('S1','Student One'))
   db.execute("INSERT INTO subjects(subject_code,title,units,year_level,semester) VALUES(?,?,?,?,?)",('A','Intro',3,1,1))
   db.execute("INSERT INTO enrollments(student_id,subject_code,status,grade,term) VALUES(?,?,?,?,?)",('S1','A','completed',2.0,'T1')); db.commit()
 def tearDown(self): self.tmp.cleanup()
 def login(self,user): return self.client.post('/login',data={'username':user,'password':'password123'},follow_redirects=True)
 def test_subject_list_requires_authentication(self): self.assertEqual(self.client.get('/api/subjects').status_code,401)
 def test_chair_can_create_subject(self):
  self.login('chair'); response=self.client.post('/api/subjects',json={'subject_code':'B','title':'Programming','units':3,'year_level':1,'semester':2})
  self.assertEqual(response.status_code,201); self.assertEqual(response.json['data']['subject_code'],'B')
 def test_subject_create_validates_payload(self):
  self.login('chair'); response=self.client.post('/api/subjects',json={'subject_code':'','title':'','units':0})
  self.assertEqual(response.status_code,400); self.assertIn('error',response.json)
 def test_student_cannot_create_subject(self):
  self.login('student'); response=self.client.post('/api/subjects',json={'subject_code':'B','title':'B','units':3,'year_level':1,'semester':1})
  self.assertEqual(response.status_code,403)
 def test_student_can_read_own_advising(self):
  self.login('student'); self.assertEqual(self.client.get('/api/students/S1/advising').status_code,200)
 def test_student_cannot_read_other_advising(self):
  self.login('student'); self.assertEqual(self.client.get('/api/students/S2/advising').status_code,403)
 def test_students_support_search_and_filters(self):
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.executemany(
    'INSERT INTO students(student_id,full_name,program,year_level) VALUES(?,?,?,?)',
    [
     ('26-LN-0001','Alexandra Cruz','BS Computer Engineering',3),
     ('26-LN-0002','Alexis Tan','BS Information Technology',3),
     ('26-LN-0003','Jordan Lee','BS Computer Engineering',2),
    ],
   )
   db.commit()
  self.login('adviser')

  response=self.client.get('/students?search=26-ln-0001')
  self.assertEqual(response.status_code,200)
  self.assertIn(b'26-LN-0001',response.data)
  self.assertNotIn(b'26-LN-0002',response.data)
  self.assertIn(b'1 matching student',response.data)

  response=self.client.get('/students?search=aLeX')
  self.assertIn(b'26-LN-0001',response.data)
  self.assertIn(b'26-LN-0002',response.data)
  self.assertIn(b'2 matching students',response.data)

  response=self.client.get('/students?program=BS%20Computer%20Engineering')
  self.assertIn(b'26-LN-0001',response.data)
  self.assertIn(b'26-LN-0003',response.data)
  self.assertNotIn(b'26-LN-0002',response.data)
  self.assertIn(b'BS Information Technology',response.data)

  response=self.client.get('/students?year_level=3')
  self.assertIn(b'26-LN-0001',response.data)
  self.assertIn(b'26-LN-0002',response.data)
  self.assertNotIn(b'26-LN-0003',response.data)

  response=self.client.get(
   '/students?search=alex&program=BS%20Computer%20Engineering&year_level=3'
  )
  self.assertIn(b'26-LN-0001',response.data)
  self.assertNotIn(b'26-LN-0002',response.data)
  self.assertNotIn(b'26-LN-0003',response.data)
  self.assertIn(b'1 matching student',response.data)

  response=self.client.get('/students')
  for student_id in (b'S1',b'26-LN-0001',b'26-LN-0002',b'26-LN-0003'):
   self.assertIn(student_id,response.data)
  self.assertIn(b'4 matching students',response.data)

  response=self.client.get('/students?search=not-a-real-student')
  self.assertIn(b'0 matching students',response.data)
  self.assertIn(b'No students match these search and filter options.',response.data)
 def test_adviser_print_includes_imported_grade_history(self):
  self.login('adviser'); response=self.client.get('/advising/S1/print')
  self.assertEqual(response.status_code,200); self.assertIn(b'Imported grade history',response.data)
  self.assertIn(b'Programming',response.data) if b'Programming' in response.data else self.assertIn(b'Intro',response.data)
 def test_save_as_pdf_actions_download_without_print_preview(self):
  self.login('adviser')
  for path in ('/students','/students/S1','/advising/S1/print'):
   response=self.client.get(path)
   self.assertEqual(response.status_code,200)
   self.assertIn(b'href="/advising/S1/pdf"',response.data)
   self.assertNotIn(b'window.print()',response.data)
 def test_student_list_paginates_after_ten_matching_records(self):
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.executemany(
    'INSERT INTO students(student_id,full_name,program,year_level) VALUES(?,?,?,?)',
    [(f'S{index:02d}',f'Student {index:02d}','BS Information Technology',1) for index in range(2,13)]
   )
   db.commit()
  self.login('adviser')
  first=self.client.get('/students')
  second=self.client.get('/students?page=2')
  self.assertEqual(first.status_code,200)
  self.assertEqual(second.status_code,200)
  self.assertIn(b'12 matching students',first.data)
  self.assertIn(b'aria-current="page">1</span>',first.data)
  self.assertIn(b'Student 12',second.data)
 def test_year_pagination_markup_and_action_styles_are_present(self):
  self.login('chair')
  response=self.client.get('/curriculum')
  self.assertEqual(response.status_code,200)
  for year in range(1,5):
   self.assertIn(f'data-year="{year}"'.encode(),response.data)
  self.assertIn(b'curriculum-edit',response.data)
  self.assertIn(b'curriculum-delete',response.data)
 def test_adviser_dashboard_has_dynamic_student_and_import_pagination(self):
  self.login('adviser')
  response=self.client.get('/dashboard')
  self.assertEqual(response.status_code,200)
  self.assertIn(b'Student progress snapshot',response.data)
  self.assertIn(b'LATEST IMPORT ACTIVITY',response.data)
  self.assertIn(b'Recent grade records',response.data)
  self.assertIn(b'<th>Student ID</th><th>Subject</th><th>Status</th><th>Grade</th><th>Term</th>',response.data)
  self.assertIn(b'href="/imports/grades"',response.data)
  self.assertIn(b'<td>S1</td><td>A</td><td>Completed</td>',response.data)
  self.assertNotIn(b'aria-label="Student progress pagination"',response.data)
  self.assertNotIn(b'aria-label="Pagination"',response.data)
 def test_student_list_pagination_threshold_is_ten(self):
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.executemany(
    'INSERT INTO students(student_id,full_name) VALUES(?,?)',
    [(f'T{index:02d}',f'Threshold Student {index:02d}') for index in range(2,10)]
   )
   db.commit()
  self.login('adviser')
  nine=self.client.get('/students')
  self.assertNotIn(b'aria-label="Pagination"',nine.data)
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.execute('INSERT INTO students(student_id,full_name) VALUES(?,?)',('T10','Threshold Student 10'))
   db.commit()
  ten=self.client.get('/students')
  self.assertIn(b'aria-label="Pagination"',ten.data)
  self.assertIn(b'aria-current="page">1</span>',ten.data)
 def test_adviser_dashboard_pagination_threshold_is_ten(self):
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.executemany(
    'INSERT INTO students(student_id,full_name) VALUES(?,?)',
    [(f'D{index:02d}',f'Dashboard Student {index:02d}') for index in range(2,10)]
   )
   db.executemany(
    'INSERT INTO enrollments(student_id,subject_code,status,grade,term,imported_at) VALUES(?,?,?,?,?,?)',
    [(f'D{index:02d}','A','completed',2.0,'Term','2026-01-{0:02d} 00:00:00'.format(index))
     for index in range(2,10)]
   )
   db.execute('INSERT INTO students(student_id,full_name) VALUES(?,?)',('D10','Dashboard Student 10'))
   db.execute(
    'INSERT INTO enrollments(student_id,subject_code,status,grade,term,imported_at) VALUES(?,?,?,?,?,?)',
    ('D10','A','completed',2.0,'Term','2026-01-10 00:00:00')
   )
   db.execute("UPDATE enrollments SET imported_at='2025-01-01 00:00:00' WHERE student_id='S1'")
   db.commit()
  self.login('adviser')
  response=self.client.get('/dashboard')
  self.assertIn(b'aria-label="Student progress pagination"',response.data)
  self.assertIn(b'aria-label="Pagination"',response.data)
  self.assertLess(response.data.index(b'<td>D10</td>'),response.data.index(b'<td>D09</td>'))
  self.assertIn(b'<td>S1</td>',response.data)
 def test_chair_grade_records_api_uses_role_guard_and_timestamp_pagination(self):
  self.assertEqual(self.client.get('/api/dashboard/grade-records').status_code,401)
  self.login('student')
  self.assertEqual(self.client.get('/api/dashboard/grade-records').status_code,403)
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.executemany(
    'INSERT INTO enrollments(student_id,subject_code,status,grade,term,imported_at) VALUES(?,?,?,?,?,?)',
    [('S1','A','completed',2.0,f'Term {index}','2026-01-{0:02d} 00:00:00'.format(index))
     for index in range(2,12)]
   )
   db.execute("UPDATE enrollments SET imported_at='2025-01-01 00:00:00' WHERE term='T1'")
   db.commit()
  self.login('chair')
  first=self.client.get('/api/dashboard/grade-records?page=1')
  second=self.client.get('/api/dashboard/grade-records?page=2')
  self.assertEqual(first.status_code,200)
  self.assertEqual(len(first.json['records']),10)
  self.assertEqual(first.json['total_records'],11)
  self.assertEqual(first.json['total_pages'],2)
  self.assertEqual(first.json['records'][0]['term'],'Term 11')
  self.assertEqual(len(second.json['records']),1)
  self.assertEqual(second.json['records'][0]['term'],'T1')
 def test_chair_dashboard_uses_ajax_controls_and_year_semester_columns(self):
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.executemany(
    'INSERT INTO subjects(subject_code,title,units,year_level,semester,description) VALUES(?,?,?,?,?,?)',
    [
     ('A2','Year One Second',3,1,2,'IT'),
     ('B1','Year Two First',3,2,1,'General Education'),
     ('C3','Year Three Summer',2,3,3,'Elective'),
     ('D2','Year Four Second',3,4,2,'IT'),
    ]
   )
   db.commit()
  self.login('chair')
  response=self.client.get('/dashboard')
  self.assertEqual(response.status_code,200)
  self.assertIn(b'data-endpoint="/api/dashboard/grade-records"',response.data)
  self.assertIn(b'grade-records-pagination',response.data)
  self.assertIn(b'Year 1',response.data)
  self.assertIn(b'Semester 1',response.data)
  self.assertIn(b'Semester 2',response.data)
  for code in (b'A',b'A2',b'B1',b'C3',b'D2'):
   self.assertIn(code,response.data)
  with open('static/js/app.js','r',encoding='utf-8') as js_file:
   javascript=js_file.read()
  self.assertIn("fetch(endpoint",javascript)
  self.assertIn("Math.floor((page - 1) / 10) * 10 + 1",javascript)
  self.assertIn("Math.min(first + 9, pages)",javascript)
  self.assertIn("body.replaceChildren(fragment)",javascript)
  self.assertIn("previous.disabled = page === 1",javascript)
  self.assertIn("next.disabled = page === pages",javascript)
  with open('static/css/style.css','r',encoding='utf-8') as css_file:
   css=css_file.read()
  self.assertIn('.curriculum-semester-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))',css)
  self.assertIn('@media(max-width:700px){.curriculum-semester-grid{grid-template-columns:minmax(0,1fr)}',css)
 def test_review_history_pagination_appears_at_exactly_ten_records(self):
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   db.executemany(
    'INSERT INTO enrollments(student_id,subject_code,status,grade,term) VALUES(?,?,?,?,?)',
    [('S1','A','completed',2.0,f'Term {index}') for index in range(2,11)]
   )
   db.commit()
  self.login('adviser')
  response=self.client.get('/students/S1')
  self.assertEqual(response.data.count(b'data-history-row'),10)
  with open('static/js/app.js','r',encoding='utf-8') as js_file:
   javascript=js_file.read()
  self.assertIn('if (rows.length < 10)',javascript)
  self.assertIn('const totalPages = Math.ceil(rows.length / 10)',javascript)
 def test_refined_pill_pagination_and_review_layout_styles(self):
  with open('static/css/style.css','r',encoding='utf-8') as css_file:
   css=css_file.read()
  self.assertIn('width:fit-content',css)
  self.assertIn('justify-content:center',css)
  self.assertIn('.review-layout{',css)
  self.assertIn('grid-template-columns:repeat(2,minmax(0,1fr))',css)
  self.assertIn('.review-layout{width:100%;grid-template-columns:1fr}',css)
 def test_review_layout_and_checklist_entry_pagination_markup(self):
  self.login('adviser')
  response=self.client.get('/students/S1')
  self.assertEqual(response.status_code,200)
  self.assertIn(b'review-card-eligible',response.data)
  self.assertIn(b'review-card-blocked',response.data)
  self.assertIn(b'Remaining checklist',response.data)
  self.assertIn(b'Imported grade history',response.data)
  self.assertIn(b'review-checklist-entry-pagination',response.data)
 def test_remaining_checklist_supports_ten_entry_pagination_across_years(self):
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   for year in (1,2):
    db.executemany(
     'INSERT INTO subjects(subject_code,title,units,year_level,semester) VALUES(?,?,?,?,?)',
     [(f'R{year}{index:02d}',f'Remaining Subject {year}-{index:02d}',3,year,1)
      for index in range(1,13)]
    )
   db.commit()
  self.login('adviser')
  response=self.client.get('/students/S1')
  self.assertEqual(response.status_code,200)
  for index in range(1,13):
   self.assertIn(f'R1{index:02d}'.encode(),response.data)
   self.assertIn(f'R2{index:02d}'.encode(),response.data)
  with open('static/js/app.js','r',encoding='utf-8') as js_file:
   javascript=js_file.read()
  self.assertIn('matching.slice((currentEntryPage - 1) * 10, currentEntryPage * 10)',javascript)
  self.assertIn("row.style.display = 'none'",javascript)
  self.assertIn("row.style.display = ''",javascript)
  self.assertIn('currentEntryPage = 1',javascript)
  self.assertIn('const showPagination = matching.length >= 10',javascript)
 def test_review_history_table_fits_card_and_wraps_long_values(self):
  self.login('adviser')
  response=self.client.get('/students/S1')
  self.assertEqual(response.status_code,200)
  self.assertIn(b'review-history-table',response.data)
  with open('static/css/style.css','r',encoding='utf-8') as css_file:
   css=css_file.read()
  self.assertIn('min-width:0;\n  table-layout:fixed',css)
  self.assertIn('overflow-wrap:anywhere',css)
  self.assertIn('.review-history-table-wrap{overflow-x:hidden}',css)
 def test_adviser_can_download_academic_record_pdf(self):
  self.login('adviser'); response=self.client.get('/advising/S1/pdf')
  self.assertEqual(response.status_code,200)
  self.assertEqual(response.mimetype,'application/pdf')
  self.assertIn('attachment; filename=Student_Academic_Record_S1.pdf',response.headers['Content-Disposition'])
  self.assertTrue(response.data.startswith(b'%PDF-'))
  with self.app.app_context():
   from models.database import get_db
   db=get_db()
   self.assertEqual(db.execute('SELECT COUNT(*) FROM advising_sheets').fetchone()[0],0)
   self.assertEqual(db.execute('SELECT COUNT(*) FROM enrollments WHERE student_id=?',('S1',)).fetchone()[0],1)
 def test_student_cannot_download_academic_record_pdf(self):
  self.login('student'); response=self.client.get('/advising/S1/pdf')
  self.assertEqual(response.status_code,403)
 def test_calendar_formats_holiday_dates_only_for_display(self):
  self.login('adviser')
  holidays=[
   {'date':'2026-01-01','name':'New Year'},
   {'date':'2026-02-17','name':'Lunar New Year'},
   {'date':'2026-04-02','name':'Maundy Thursday'},
   {'date':'not-a-date','name':'Invalid date'},
   {'name':'Missing date'},
  ]
  with patch('app.get_ph_holidays',return_value=holidays):
   response=self.client.get('/calendar?year=2026')
  self.assertEqual(response.status_code,200)
  for formatted in (b'January 1, 2026',b'February 17, 2026',b'April 2, 2026'):
   self.assertIn(formatted,response.data)
  self.assertIn(b'not-a-date',response.data)
  self.assertIn('\u2014'.encode(),response.data)
  self.assertEqual(holidays[0]['date'],'2026-01-01')
 def test_navigation_order_is_specific_to_adviser_role(self):
  expected_orders={
   'adviser':['Dashboard','Curriculum','Students','Grade Import','Term Calendar','Academic Schedule','Pipeline','Architecture','UI Review'],
   'chair':['Dashboard','Curriculum','Students','Student Schedule Management','Grade Import','Pipeline','Term Calendar','Architecture','UI Review'],
   'student':['Dashboard','Curriculum','Term Calendar','Schedule','Architecture','UI Review'],
  }
  for username,expected in expected_orders.items():
   self.login(username); response=self.client.get('/architecture')
   self.assertEqual(response.status_code,200)
   start=response.data.index(b'<nav aria-label="Main navigation">')
   end=response.data.index(b'</nav>',start)
   nav=response.data[start:end]
   positions=[nav.index(f'>{label}</a>'.encode()) for label in expected]
   self.assertEqual(positions,sorted(positions),username)
   self.assertEqual(nav.count(b'<a '),len(expected),username)
 def test_publish_button_is_clickable_and_reports_hour_validation(self):
  self.login('chair')
  with self.app.app_context():
   from models.database import get_db
   from services.scheduling import SchedulingService
   service=SchedulingService(get_db())
   term_id=service.create_term('2026-2027','First Semester','2026-08-01','2026-12-15',1)
   get_db().execute(
    "INSERT OR IGNORE INTO subjects(subject_code,title,units,year_level,semester) "
    "VALUES('B','Programming 2',3,1,1)"
   )
   get_db().commit()
   schedule_id=service.ensure_student_schedule('S1','2026-2027','First Semester',1)

  page=self.client.get(f'/student-schedule-management?term_id={term_id}&student_id=S1')
  self.assertEqual(page.status_code,200)
  self.assertIn(b'>Publish Schedule</button>',page.data)

  response=self.client.post('/student-schedule-management',data={
   'action':'publish','student_id':'S1','term_id':str(term_id),
  })
  self.assertEqual(response.status_code,200)
  self.assertIn(b'Add at least one subject',response.data)

  with self.app.app_context():
   from models.database import get_db
   from services.scheduling import SchedulingService
   service=SchedulingService(get_db())
   for day in ('Monday','Wednesday','Friday'):
    service.create_student_meeting(schedule_id,'B',day,'08:00','09:00','Room 1')
  response=self.client.post('/student-schedule-management',data={
   'action':'publish','student_id':'S1','term_id':str(term_id),
  })
  self.assertEqual(response.status_code,200)
  self.assertIn(b'Student timetable published.',response.data)
  with self.app.app_context():
   from models.database import get_db
   status=get_db().execute('SELECT status FROM student_schedules WHERE id=?',(schedule_id,)).fetchone()['status']
   self.assertEqual(status,'published')
 def test_student_schedule_uses_only_the_assigned_section(self):
  self.login('chair')
  with self.app.app_context():
   from models.database import get_db
   from services.scheduling import SchedulingService
   db=get_db()
   db.execute(
    "INSERT INTO subjects(subject_code,title,units,year_level,semester) VALUES(?,?,?,?,?)",
    ('B','Programming 2',3,1,2),
   )
   db.commit()
   service=SchedulingService(db)
   term_id=service.create_term('2027-2028','First Semester','2027-08-01','2027-12-15',1)
   schedule_id=service.ensure_student_schedule('S1','2027-2028','First Semester',1)
   for day in ('Monday','Wednesday','Friday'):
    service.create_student_meeting(schedule_id,'B',day,'08:00','09:00','Room A')
   service.publish_student_schedule(schedule_id,term_id)

  self.login('student')
  response=self.client.get(f'/api/scheduling/students/S1/schedule?term_id={term_id}')
  self.assertEqual(response.status_code,200)
  self.assertEqual([row['subject_code'] for row in response.json['data']['assignments']],['B'])
  self.assertEqual({row['day_of_week'] for row in response.json['data']['meetings']},
                   {'Monday','Wednesday','Friday'})
  self.assertEqual(self.client.get('/api/scheduling/students/S2/schedule').status_code,403)
  response=self.client.get(f'/schedule?term_id={term_id}')
  self.assertEqual(response.status_code,200)
  self.assertIn(b'Programming 2',response.data)
 def test_only_chair_can_create_sections(self):
  self.login('chair')
  with self.app.app_context():
   from models.database import get_db
   from services.scheduling import SchedulingService
   service=SchedulingService(get_db())
   term_id=service.create_term('2028-2029','First Semester','2028-08-01','2028-12-15',1)
   offering_id=service.create_offering(term_id,'A')
  self.login('student')
  response=self.client.post('/api/scheduling/sections',json={
   'offering_id':offering_id,'section_code':'A',
  })
  self.assertEqual(response.status_code,403)
  self.login('adviser')
  response=self.client.post('/api/scheduling/sections',json={
   'offering_id':offering_id,'section_code':'A',
  })
  self.assertEqual(response.status_code,403)
  self.login('chair')
  response=self.client.post('/api/scheduling/sections',json={
   'offering_id':offering_id,'section_code':'A',
  })
  self.assertEqual(response.status_code,201)
 def test_compare_page_uses_before_and_engineered_screenshots(self):
  response=self.client.get('/compare')
  self.assertEqual(response.status_code,200)
  self.assertIn(b'/static/img/before-ui.png',response.data)
  self.assertIn(b'/static/img/engineered-ui.png',response.data)
  for image in ('before-ui.png','engineered-ui.png'):
   image_response=self.client.get(f'/static/img/{image}')
   self.assertEqual(image_response.status_code,200)
   self.assertEqual(image_response.mimetype,'image/png')
   image_response.get_data()
   image_response.close()

if __name__=='__main__': unittest.main()

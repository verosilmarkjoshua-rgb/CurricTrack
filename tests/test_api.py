import tempfile, unittest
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
 def test_adviser_print_includes_imported_grade_history(self):
  self.login('adviser'); response=self.client.get('/advising/S1/print')
  self.assertEqual(response.status_code,200); self.assertIn(b'Imported grade history',response.data)
  self.assertIn(b'Programming',response.data) if b'Programming' in response.data else self.assertIn(b'Intro',response.data)

if __name__=='__main__': unittest.main()

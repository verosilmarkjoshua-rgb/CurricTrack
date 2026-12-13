import csv, sqlite3, tempfile, unittest
from pathlib import Path
from pipeline.stages import AcquireStage, ValidateStage, CleanStage, ProcessStage, StoreStage, ServeStage, PipelineStage, PipelineError

class TestPipelineStages(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'grades.csv'
  with self.path.open('w',newline='') as f:
   w=csv.DictWriter(f,fieldnames=['student_id','subject_code','status','grade','term']); w.writeheader()
   w.writerow({'student_id':'S1','subject_code':'A','status':'completed','grade':'2.00','term':'T1'})
   w.writerow({'student_id':'S1','subject_code':'A','status':'completed','grade':'2.00','term':'T1'})
   w.writerow({'student_id':'S1','subject_code':'B','status':'completed','grade':'8','term':'T1'})
 def tearDown(self): self.tmp.cleanup()
 def test_acquire_reads_csv(self): self.assertEqual(len(AcquireStage(self.path).run(None)[0]),3)
 def test_acquire_missing_file_raises_custom_exception(self):
  with self.assertRaises(PipelineError): AcquireStage(self.path/'missing.csv').run(None)
 def test_validate_rejects_invalid_grade(self):
  result=ValidateStage().run(AcquireStage(self.path).run(None)[0])[0]
  self.assertEqual(len(result['valid']),2); self.assertEqual(len(result['rejected']),1)
 def test_validate_rejects_wrong_type(self):
  with self.assertRaises(TypeError): ValidateStage().run('bad')
 def test_clean_removes_duplicate_using_set(self):
  validated=ValidateStage().run(AcquireStage(self.path).run(None)[0])[0]
  result=CleanStage().run(validated)[0]
  self.assertEqual(len(result['records']),1)
 def test_process_applies_passing_rule(self):
  data={'records':[{'status':'completed','grade':3.0}], 'rejected':[]}
  self.assertTrue(ProcessStage().run(data)[0]['records'][0]['is_passing'])

 def test_acquire_empty_csv_boundary(self):
  empty=Path(self.tmp.name)/'empty.csv'; empty.write_text('student_id,subject_code,status,grade,term\n',encoding='utf-8')
  self.assertEqual(AcquireStage(empty).run(None)[0],[])
 def test_validate_grade_range_boundaries(self):
  rows=[{'student_id':'S1','subject_code':'A','status':'completed','grade':'1.00','term':'T1'},
        {'student_id':'S2','subject_code':'A','status':'failed','grade':'5.00','term':'T1'}]
  self.assertEqual(len(ValidateStage().run(rows)[0]['valid']),2)
 def test_validate_requires_grade_for_final_status(self):
  rows=[{'student_id':'S1','subject_code':'A','status':'completed','grade':'','term':'T1'},
        {'student_id':'S2','subject_code':'A','status':'failed','grade':'','term':'T1'}]
  result=ValidateStage().run(rows)[0]
  self.assertEqual(len(result['valid']),0)
  self.assertEqual(len(result['rejected']),2)
 def test_validate_matches_status_to_grade(self):
  rows=[{'student_id':'S1','subject_code':'A','status':'completed','grade':'5.00','term':'T1'},
        {'student_id':'S2','subject_code':'A','status':'failed','grade':'2.00','term':'T1'},
        {'student_id':'S3','subject_code':'A','status':'COMPLETED','grade':'3.00','term':'T1'}]
  result=ValidateStage().run(rows)[0]
  self.assertEqual(len(result['valid']),1)
  self.assertEqual(result['valid'][0]['status'],'completed')
  self.assertEqual(len(result['rejected']),2)
 def test_clean_trims_whitespace(self):
  data={'valid':[{'student_id':' S1 ','subject_code':' A ','status':'COMPLETED','grade':'2.00','term':' T1 '}], 'rejected':[]}
  cleaned=CleanStage().run(data)[0]['records'][0]
  self.assertEqual(cleaned['student_id'],'S1'); self.assertEqual(cleaned['status'],'completed')
 def test_process_failing_grade_boundary(self):
  data={'records':[{'status':'completed','grade':3.01}], 'rejected':[]}
  self.assertFalse(ProcessStage().run(data)[0]['records'][0]['is_passing'])
 def test_store_positive_and_unknown_record_negative(self):
  db=sqlite3.connect(':memory:'); db.execute('CREATE TABLE students(student_id TEXT)'); db.execute('CREATE TABLE subjects(subject_code TEXT)')
  db.execute('CREATE TABLE enrollments(student_id TEXT,subject_code TEXT,status TEXT,grade REAL,term TEXT)')
  db.execute("INSERT INTO students VALUES('S1')"); db.execute("INSERT INTO subjects VALUES('A')")
  result=StoreStage(db).run({'records':[{'student_id':'S1','subject_code':'A','status':'completed','grade':2.0,'term':'T1'},
                                      {'student_id':'S1','subject_code':'UNKNOWN','status':'completed','grade':2.0,'term':'T1'}], 'rejected':[]})[0]
  self.assertEqual(result['inserted'],1); self.assertEqual(len(result['rejected']),1)
 def test_store_duplicate_existing_boundary(self):
  db=sqlite3.connect(':memory:'); db.execute('CREATE TABLE students(student_id TEXT)'); db.execute('CREATE TABLE subjects(subject_code TEXT)')
  db.execute('CREATE TABLE enrollments(student_id TEXT,subject_code TEXT,status TEXT,grade REAL,term TEXT)')
  db.execute("INSERT INTO students VALUES('S1')"); db.execute("INSERT INTO subjects VALUES('A')"); db.execute("INSERT INTO enrollments VALUES('S1','A','completed',2,'T1')")
  result=StoreStage(db).run({'records':[{'student_id':'S1','subject_code':'A','status':'completed','grade':2.0,'term':'T1'}], 'rejected':[]})[0]
  self.assertEqual(result['inserted'],0); self.assertEqual(len(result['rejected']),1)
 def test_serve_stage_positive_and_empty_boundary(self):
  result=ServeStage().run({'inserted':2,'records':[{'student_id':'S1'}],'rejected':[]})[0]
  self.assertEqual(result['imported'],2)
  empty=ServeStage().run({'inserted':0,'records':[],'rejected':[]})[0]
  self.assertEqual(empty['records'],[])

 def test_stage_inheritance_and_polymorphism(self):
  class UpperStage(PipelineStage):
   def process(self,data): return data.upper()
  self.assertEqual(UpperStage().run('hello')[0],'HELLO')

if __name__=='__main__': unittest.main()

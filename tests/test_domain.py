import unittest
from models.domain import is_passing_grade, evaluate_student, PrerequisiteResolver, Subject

class TestAcademicRules(unittest.TestCase):
 def test_passing_grade_boundary(self): self.assertTrue(is_passing_grade('3.00'))
 def test_failing_grade(self): self.assertFalse(is_passing_grade('3.01'))
 def test_blank_and_invalid_grade(self): self.assertFalse(is_passing_grade('')); self.assertFalse(is_passing_grade('N/A'))
 def test_eligible_subject_requires_all_prerequisites(self):
  subjects=[{'subject_code':'A','prerequisites':[]},{'subject_code':'B','prerequisites':['A']},{'subject_code':'C','prerequisites':['B']}]
  enrollments=[{'student_id':'S1','subject_code':'A','status':'completed','grade':2.0}]
  result=evaluate_student(subjects,enrollments,'S1')
  self.assertEqual([s['subject_code'] for s in result['eligible']],['B'])
 def test_subject_rejects_zero_units(self):
  with self.assertRaises(ValueError): Subject('A','Test',0,1,1)
 def test_recursive_prerequisite_chain(self):
  resolver=PrerequisiteResolver([{'subject_code':'A','prerequisites':[]},{'subject_code':'B','prerequisites':['A']},{'subject_code':'C','prerequisites':['B']}])
  self.assertEqual(resolver.dependency_tree('C'),['A','B'])

if __name__=='__main__': unittest.main()

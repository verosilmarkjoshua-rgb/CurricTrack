import sqlite3
import unittest
from services.advising import AdvisingService


class TestNextTermRecommendations(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            CREATE TABLE students(student_id TEXT PRIMARY KEY, year_level INTEGER);
            CREATE TABLE subjects(subject_code TEXT PRIMARY KEY, title TEXT, units REAL,
                                  year_level INTEGER, semester INTEGER, description TEXT);
            CREATE TABLE prerequisites(subject_code TEXT, prerequisite_code TEXT);
            CREATE TABLE enrollments(student_id TEXT, subject_code TEXT, status TEXT,
                                     grade REAL, term TEXT);
            INSERT INTO students VALUES ('S1', 1);
            INSERT INTO subjects VALUES ('A','Programming 1',3,1,1,'IT');
            INSERT INTO subjects VALUES ('B','Programming 2',3,1,2,'IT');
            INSERT INTO subjects VALUES ('C','Gen Ed 2',3,1,2,'General Education');
            INSERT INTO subjects VALUES ('D','Year 2 IT',3,2,1,'IT');
            INSERT INTO prerequisites VALUES ('B','A');
        ''')
        self.service = AdvisingService(self.db)

    def tearDown(self):
        self.db.close()

    def test_recommendations_are_limited_to_next_semester(self):
        self.db.execute("INSERT INTO enrollments VALUES ('S1','A','completed',2.0,'T1')")
        result = self.service.evaluate('S1')
        self.assertEqual(result['next_term']['year_level'], 1)
        self.assertEqual(result['next_term']['semester'], 2)
        self.assertEqual({s['subject_code'] for s in result['eligible']}, {'B', 'C'})

    def test_failed_prerequisite_blocks_dependent_subject(self):
        self.db.execute("INSERT INTO enrollments VALUES ('S1','A','completed',5.0,'T1')")
        result = self.service.evaluate('S1')
        self.assertEqual({s['subject_code'] for s in result['eligible']}, {'C'})
        blocked = {s['subject_code']: s['missing_prerequisites'] for s in result['blocked_subjects']}
        self.assertEqual(blocked, {'B': ['A']})

    def test_passing_prerequisite_removes_subject_from_blocked_list(self):
        self.db.execute("INSERT INTO enrollments VALUES ('S1','A','completed',2.0,'T1')")
        result = self.service.evaluate('S1')
        self.assertEqual({s['subject_code'] for s in result['eligible']}, {'B', 'C'})
        self.assertEqual(result['blocked_subjects'], [])

    def test_failed_subject_is_listed_for_retake(self):
        self.db.execute("INSERT INTO enrollments VALUES ('S1','A','failed',5.0,'T1')")
        result = self.service.evaluate('S1')
        self.assertEqual({s['subject_code'] for s in result['retake_subjects']}, {'A'})
        self.assertEqual({s['subject_code'] for s in result['blocked_subjects']}, {'B'})

    def test_student_without_history_starts_at_first_semester(self):
        result = self.service.evaluate('S1')
        self.assertEqual(result['next_term']['semester'], 1)
        self.assertEqual({s['subject_code'] for s in result['eligible']}, {'A'})


if __name__ == '__main__':
    unittest.main()

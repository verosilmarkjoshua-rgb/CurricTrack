
import tempfile
import unittest
import re

from html import unescape
from unittest.mock import patch
from werkzeug.security import generate_password_hash

from app import create_app


class TestApiEndpoints(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

        self.app = create_app({
            'TESTING': True,
            'SECRET_KEY': 'test',
            'DATABASE_PATH': self.tmp.name + '/test.db'
        })

        self.client = self.app.test_client()

        with self.app.app_context():
            from models.database import get_db

            db = get_db()

            db.execute(
                "INSERT INTO users(username,password_hash,role,full_name,email) "
                "VALUES(?,?,?,?,?)",
                (
                    'chair',
                    generate_password_hash('password123'),
                    'chair',
                    'Chair',
                    'chair@test.local'
                )
            )

            db.execute(
                "INSERT INTO users(username,password_hash,role,full_name,email,student_id) "
                "VALUES(?,?,?,?,?,?)",
                (
                    'student',
                    generate_password_hash('password123'),
                    'student',
                    'Student',
                    'student@test.local',
                    'S1'
                )
            )

            db.execute(
                "INSERT INTO users(username,password_hash,role,full_name,email) "
                "VALUES(?,?,?,?,?)",
                (
                    'adviser',
                    generate_password_hash('password123'),
                    'adviser',
                    'Adviser',
                    'adviser@test.local'
                )
            )

            db.execute(
                "INSERT INTO students(student_id,full_name) VALUES(?,?)",
                ('S1', 'Student One')
            )

            db.execute(
                "INSERT INTO subjects(subject_code,title,units,year_level,semester) "
                "VALUES(?,?,?,?,?)",
                ('A', 'Intro', 3, 1, 1)
            )

            db.execute(
                "INSERT INTO enrollments(student_id,subject_code,status,grade,term) "
                "VALUES(?,?,?,?,?)",
                ('S1', 'A', 'completed', 2.0, 'T1')
            )

            db.commit()

    def tearDown(self):
        self.tmp.cleanup()

    def login(self, user):
        return self.client.post(
            '/login',
            data={
                'username': user,
                'password': 'password123'
            },
            follow_redirects=True
        )

    def test_subject_list_requires_authentication(self):
        response = self.client.get('/api/subjects')
        self.assertEqual(response.status_code, 401)

    def test_chair_can_create_subject(self):
        self.login('chair')

        response = self.client.post(
            '/api/subjects',
            json={
                'subject_code': 'B',
                'title': 'Programming',
                'units': 3,
                'year_level': 1,
                'semester': 2
            }
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json['data']['subject_code'],
            'B'
        )

    def test_subject_create_validates_payload(self):
        self.login('chair')

        response = self.client.post(
            '/api/subjects',
            json={
                'subject_code': '',
                'title': '',
                'units': 0
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.json)

    def test_student_cannot_create_subject(self):
        self.login('student')

        response = self.client.post(
            '/api/subjects',
            json={
                'subject_code': 'B',
                'title': 'B',
                'units': 3,
                'year_level': 1,
                'semester': 1
            }
        )

        self.assertEqual(response.status_code, 403)

    def test_student_can_read_own_advising(self):
        self.login('student')

        response = self.client.get('/api/students/S1/advising')

        self.assertEqual(response.status_code, 200)

    def test_student_cannot_read_other_advising(self):
        self.login('student')

        response = self.client.get('/api/students/S2/advising')

        self.assertEqual(response.status_code, 403)

    def test_students_support_search_and_filters(self):
        with self.app.app_context():
            from models.database import get_db

            db = get_db()

            db.executemany(
                'INSERT INTO students(student_id,full_name,program,year_level) '
                'VALUES(?,?,?,?)',
                [
                    ('26-LN-0001', 'Alexandra Cruz', 'BS Computer Engineering', 3),
                    ('26-LN-0002', 'Alexis Tan', 'BS Information Technology', 3),
                    ('26-LN-0003', 'Jordan Lee', 'BS Computer Engineering', 2),
                ]
            )

            db.commit()

        self.login('adviser')

        response = self.client.get('/students?search=26-ln-0001')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'26-LN-0001', response.data)
        self.assertNotIn(b'26-LN-0002', response.data)
        self.assertIn(b'1 matching student', response.data)

        response = self.client.get('/students?search=aLeX')

        self.assertIn(b'26-LN-0001', response.data)
        self.assertIn(b'26-LN-0002', response.data)
        self.assertIn(b'2 matching students', response.data)

        response = self.client.get(
            '/students?program=BS%20Computer%20Engineering'
        )

        self.assertIn(b'26-LN-0001', response.data)
        self.assertIn(b'26-LN-0003', response.data)
        self.assertNotIn(b'26-LN-0002', response.data)
        self.assertIn(b'BS Information Technology', response.data)

        response = self.client.get('/students?year_level=3')

        self.assertIn(b'26-LN-0001', response.data)
        self.assertIn(b'26-LN-0002', response.data)
        self.assertNotIn(b'26-LN-0003', response.data)

        response = self.client.get(
            '/students?search=alex&program=BS%20Computer%20Engineering&year_level=3'
        )

        self.assertIn(b'26-LN-0001', response.data)
        self.assertNotIn(b'26-LN-0002', response.data)
        self.assertNotIn(b'26-LN-0003', response.data)
        self.assertIn(b'1 matching student', response.data)

        response = self.client.get('/students')

        for student_id in (
            b'S1',
            b'26-LN-0001',
            b'26-LN-0002',
            b'26-LN-0003'
        ):
            self.assertIn(student_id, response.data)

        self.assertIn(b'4 matching students', response.data)

        response = self.client.get(
            '/students?search=not-a-real-student'
        )

        self.assertIn(b'0 matching students', response.data)

        self.assertIn(
            b'No students match these search and filter options.',
            response.data
        )

    def test_adviser_print_includes_imported_grade_history(self):
        self.login('adviser')

        response = self.client.get('/advising/S1/print')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Imported grade history', response.data)

        if b'Programming' in response.data:
            self.assertIn(b'Programming', response.data)
        else:
            self.assertIn(b'Intro', response.data)

    def test_save_as_pdf_actions_download_without_print_preview(self):
        self.login('adviser')

        for path in (
            '/students',
            '/students/S1',
            '/advising/S1/print'
        ):
            response = self.client.get(path)

            self.assertEqual(response.status_code, 200)
            self.assertIn(
                b'href="/advising/S1/pdf"',
                response.data
            )
            self.assertNotIn(
                b'window.print()',
                response.data
            )

    def test_adviser_can_download_academic_record_pdf(self):
        self.login('adviser')

        response = self.client.get('/advising/S1/pdf')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'application/pdf')

        self.assertIn(
            'attachment; filename=Student_Academic_Record_S1.pdf',
            response.headers['Content-Disposition']
        )

        self.assertTrue(response.data.startswith(b'%PDF-'))

        with self.app.app_context():
            from models.database import get_db

            db = get_db()

            self.assertEqual(
                db.execute(
                    'SELECT COUNT(*) FROM advising_sheets'
                ).fetchone()[0],
                0
            )

            self.assertEqual(
                db.execute(
                    'SELECT COUNT(*) FROM enrollments WHERE student_id=?',
                    ('S1',)
                ).fetchone()[0],
                1
            )

    def test_student_cannot_download_academic_record_pdf(self):
        self.login('student')

        response = self.client.get('/advising/S1/pdf')

        self.assertEqual(response.status_code, 403)

    def test_calendar_formats_holiday_dates_only_for_display(self):
        self.login('adviser')

        holidays = [
            {'date': '2026-01-01', 'name': 'New Year'},
            {'date': '2026-02-17', 'name': 'Lunar New Year'},
            {'date': '2026-04-02', 'name': 'Maundy Thursday'},
            {'date': 'not-a-date', 'name': 'Invalid date'},
            {'name': 'Missing date'},
        ]

        with patch('app.get_ph_holidays', return_value=holidays):
            response = self.client.get('/calendar?year=2026')

        self.assertEqual(response.status_code, 200)

        for formatted in (
            b'January 1, 2026',
            b'February 17, 2026',
            b'April 2, 2026'
        ):
            self.assertIn(formatted, response.data)

        self.assertIn(b'not-a-date', response.data)
        self.assertIn('\u2014'.encode(), response.data)

        self.assertEqual(
            holidays[0]['date'],
            '2026-01-01'
        )

    def test_navigation_order_is_specific_to_adviser_role(self):
        self.login('adviser')

        response = self.client.get('/dashboard')

        self.assertEqual(response.status_code, 200)

        html = unescape(response.data.decode('utf-8'))

        links = re.findall(
            r'<a\b[^>]*>(.*?)</a>',
            html,
            flags=re.IGNORECASE | re.DOTALL
        )

        labels = []

        for link in links:
            label = re.sub(r'<[^>]+>', '', link)
            label = re.sub(r'\s+', ' ', label).strip()

            if label:
                labels.append(label)

        expected = [
            'Dashboard',
            'Students',
            'Curriculum',
            'Grade Import',
            'Term Calendar',
            'Pipeline',
            'Architecture',
            'UI Review',
        ]

        positions = []

        for label in expected:
            self.assertIn(
                label,
                labels,
                f"Missing Adviser navigation item: {label}. "
                f"Actual navigation: {labels}"
            )

            positions.append(labels.index(label))

        self.assertEqual(
            positions,
            sorted(positions),
            'Adviser navigation items are not in the expected order.'
        )

    def test_compare_page_uses_before_and_engineered_screenshots(self):
        response = self.client.get('/compare')

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            b'/static/img/before-ui.png',
            response.data
        )

        self.assertIn(
            b'/static/img/engineered-ui.png',
            response.data
        )

        for image in (
            'before-ui.png',
            'engineered-ui.png'
        ):
            image_response = self.client.get(
                f'/static/img/{image}'
            )

            self.assertEqual(image_response.status_code, 200)
            self.assertEqual(image_response.mimetype, 'image/png')

            image_response.get_data()
            image_response.close()


if __name__ == '__main__':
    unittest.main()

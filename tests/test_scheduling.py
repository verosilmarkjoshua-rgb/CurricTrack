import sqlite3
import tempfile
import unittest
from pathlib import Path
from models.database import SCHEMA, migrate_scheduling_sections, migrate_student_schedules
from services.scheduling import SchedulingService, meeting_duration_minutes
from scripts.create_schedule_samples import create_schedule_samples


class TestSchedulingService(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.execute(
            "INSERT INTO users(username,password_hash,role,full_name,email) "
            "VALUES('chair','hash','chair','Chair','chair@test.local')"
        )
        self.db.execute(
            "INSERT INTO subjects(subject_code,title,units,year_level,semester) "
            "VALUES('PROG1','Programming 1',3,1,1)"
        )
        self.db.execute(
            "INSERT INTO students(student_id,full_name) VALUES('S1','Student One')"
        )
        self.db.commit()
        self.service = SchedulingService(self.db)
        self.term_id = self.service.create_term(
            '2026-2027', 'First Semester', '2026-08-01', '2026-12-15', 1
        )
        self.offering_id = self.service.create_offering(
            self.term_id, 'PROG1', '#168bff', 'draft'
        )
        self.section_id = self.service.create_section(self.offering_id, 'A')

    def tearDown(self):
        self.db.close()

    def test_weekly_hour_calculation_supports_fractional_hours(self):
        self.service.create_meeting(self.section_id, 'Tuesday', '13:00', '14:30')
        self.service.create_meeting(self.section_id, 'Thursday', '13:00', '14:30')
        status = self.service.section_hour_status(self.section_id)
        self.assertEqual(status['required_minutes'], 180)
        self.assertEqual(status['scheduled_minutes'], 180)
        self.assertTrue(status['complete'])
        self.service.publish_section(self.section_id)
        section = self.service.repository.get_section(self.section_id)
        self.assertEqual(section['status'], 'published')

    def test_under_and_over_scheduled_offerings_cannot_be_published(self):
        self.service.create_meeting(self.section_id, 'Monday', '08:00', '10:00')
        with self.assertRaisesRegex(ValueError, 'only 120 minutes'):
            self.service.publish_section(self.section_id)
        self.db.execute(
            "INSERT INTO class_meetings(offering_id,section_id,day_of_week,start_time,end_time) "
            "VALUES(?, ?, 'Tuesday', '08:00', '11:30')",
            (self.offering_id,self.section_id),
        )
        self.db.commit()
        with self.assertRaisesRegex(ValueError, 'exceeds'):
            self.service.publish_section(self.section_id)

    def test_meeting_addition_cannot_exceed_unit_limit_and_draft_stays_editable(self):
        first_id = self.service.create_meeting(
            self.section_id, 'Monday', '08:00', '10:00'
        )
        with self.assertRaisesRegex(ValueError, 'exceed the section.s weekly limit'):
            self.service.create_meeting(
                self.section_id, 'Wednesday', '08:00', '09:30'
            )
        status = self.service.section_hour_status(self.section_id)
        self.assertEqual(status['scheduled_minutes'], 120)
        self.assertEqual(status['remaining_minutes'], 60)
        self.assertFalse(status['complete'])
        self.assertEqual(
            self.service.repository.list_meetings(section_id=self.section_id)[0]['id'],
            first_id,
        )

    def test_edit_cannot_exceed_limit_and_delete_recalculates_remaining_hours(self):
        first_id = self.service.create_meeting(
            self.section_id, 'Monday', '08:00', '09:00'
        )
        second_id = self.service.create_meeting(
            self.section_id, 'Wednesday', '08:00', '09:00'
        )
        with self.assertRaisesRegex(ValueError, 'exceed the section.s weekly limit'):
            self.service.update_meeting(
                second_id, 'Wednesday', '08:00', '10:30'
            )
        status = self.service.section_hour_status(self.section_id)
        self.assertEqual(status['scheduled_minutes'], 120)
        self.assertEqual(
            self.service.repository.list_meetings(section_id=self.section_id)[1]['end_time'],
            '09:00',
        )

        self.service.update_meeting(first_id, 'Monday', '08:00', '10:00')
        self.assertEqual(
            self.service.section_hour_status(self.section_id)['scheduled_minutes'],
            180,
        )
        self.service.delete_meeting(second_id)
        status = self.service.section_hour_status(self.section_id)
        self.assertEqual(status['scheduled_minutes'], 120)
        self.assertEqual(status['remaining_minutes'], 60)

    def test_editing_published_schedule_to_incomplete_demotes_it_to_draft(self):
        meeting_id = self.service.create_meeting(
            self.section_id, 'Monday', '08:00', '11:00'
        )
        self.service.publish_section(self.section_id)
        self.service.update_meeting(
            meeting_id, 'Monday', '08:00', '10:00'
        )
        self.assertEqual(
            self.service.repository.get_section(self.section_id)['status'],
            'draft',
        )

    def test_same_offering_and_room_conflicts_are_rejected(self):
        self.service.create_meeting(self.section_id, 'Monday', '08:00', '09:00', 'Room 1')
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            self.service.create_meeting(self.section_id, 'Monday', '08:30', '09:30', 'Room 2')

    def test_duplicate_term_and_offering_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'already exist'):
            self.service.create_term(
                '2026-2027', 'First Semester', '2026-08-01', '2026-12-15', 1
            )
        with self.assertRaisesRegex(ValueError, 'already offered'):
            self.service.create_offering(self.term_id, 'PROG1')

    def test_sections_have_independent_weekly_hour_limits(self):
        section_b = self.service.create_section(self.offering_id, 'B')
        self.service.create_meeting(self.section_id, 'Tuesday', '08:00', '09:30')
        self.service.create_meeting(self.section_id, 'Thursday', '08:00', '09:30')
        self.service.create_meeting(section_b, 'Monday', '08:00', '10:00')
        status_a = self.service.section_hour_status(self.section_id)
        status_b = self.service.section_hour_status(section_b)
        self.assertEqual(status_a['scheduled_minutes'], 180)
        self.assertTrue(status_a['complete'])
        self.assertEqual(status_b['scheduled_minutes'], 120)
        self.assertEqual(status_b['remaining_minutes'], 60)
        with self.assertRaisesRegex(ValueError, 'only 120 minutes'):
            self.service.publish_section(section_b)
        self.service.create_meeting(section_b, 'Wednesday', '08:00', '09:00')
        self.service.publish_section(self.section_id)
        self.service.publish_section(section_b)
        self.assertEqual(self.service.repository.get_section(section_b)['status'], 'published')

    def test_duplicate_section_codes_and_student_subject_sections_are_rejected(self):
        section_b = self.service.create_section(self.offering_id, 'B')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.service.create_section(self.offering_id, 'b')
        for section_id, day in ((self.section_id, 'Monday'), (section_b, 'Wednesday')):
            self.service.create_meeting(section_id, day, '08:00', '11:00')
            self.service.publish_section(section_id)
        self.service.assign_student_to_section('S1', self.section_id, 1)
        with self.assertRaisesRegex(ValueError, 'another section of this subject'):
            self.service.assign_student_to_section('S1', section_b, 1)
        self.assertEqual(
            self.service.repository.list_assignments('S1')[0]['section_code'],
            'A',
        )

    def test_student_conflicts_are_checked_across_assigned_sections(self):
        self.db.execute(
            "INSERT INTO subjects(subject_code,title,units,year_level,semester) "
            "VALUES('MATH','Mathematics',3,1,1)"
        )
        self.db.commit()
        math_offering = self.service.create_offering(self.term_id, 'MATH')
        math_section = self.service.create_section(math_offering, 'B')
        self.service.create_meeting(self.section_id, 'Monday', '08:00', '11:00')
        self.service.create_meeting(math_section, 'Monday', '10:00', '13:00')
        conflicts = self.service.student_assignment_conflicts(
            'S1', [self.section_id, math_section]
        )
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]['day'], 'Monday')
        self.assertEqual(set(conflicts[0]['subjects']), {'PROG1 A', 'MATH B'})
        self.service.publish_section(self.section_id)
        self.service.publish_section(math_section)
        self.service.assign_student_to_section('S1', self.section_id, 1)
        with self.assertRaisesRegex(ValueError, 'sections overlap'):
            self.service.assign_student_to_section('S1', math_section, 1)

    def test_room_conflicts_are_checked_between_sections(self):
        section_b = self.service.create_section(self.offering_id, 'B')
        self.service.create_meeting(self.section_id, 'Monday', '08:00', '09:00', 'Room 1')
        with self.assertRaisesRegex(ValueError, 'room is already occupied'):
            self.service.create_meeting(section_b, 'Monday', '08:30', '09:30', 'room 1')
        self.service.create_meeting(section_b, 'Monday', '08:30', '09:30', 'Room 2')

    def test_recurring_meeting_duration_is_integer_minutes(self):
        self.assertEqual(meeting_duration_minutes('08:15', '09:45'), 90)


class TestSectionMigration(unittest.TestCase):
    def test_legacy_meetings_and_assignments_are_preserved_in_default_section(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        db.executescript('''
            PRAGMA foreign_keys=ON;
            CREATE TABLE users(id INTEGER PRIMARY KEY);
            CREATE TABLE students(student_id TEXT PRIMARY KEY);
            CREATE TABLE subjects(subject_code TEXT PRIMARY KEY, units REAL);
            CREATE TABLE academic_terms(id INTEGER PRIMARY KEY);
            CREATE TABLE subject_offerings(
                id INTEGER PRIMARY KEY, term_id INTEGER, subject_code TEXT,
                status TEXT
            );
            CREATE TABLE class_meetings(
                id INTEGER PRIMARY KEY, offering_id INTEGER, day_of_week TEXT,
                start_time TEXT, end_time TEXT, room TEXT, created_at TEXT,
                updated_at TEXT
            );
            CREATE TABLE student_schedule_assignments(
                id INTEGER PRIMARY KEY, student_id TEXT, offering_id INTEGER,
                assigned_by INTEGER, assigned_at TEXT, updated_at TEXT
            );
            INSERT INTO students VALUES('S1');
            INSERT INTO subjects VALUES('PROG1',3);
            INSERT INTO academic_terms VALUES(1);
            INSERT INTO subject_offerings VALUES(1,1,'PROG1','published');
            INSERT INTO class_meetings VALUES
                (1,1,'Monday','08:00','09:00','Room 1','now','now'),
                (2,1,'Wednesday','08:00','09:00','Room 1','now','now'),
                (3,1,'Friday','08:00','09:00','Room 1','now','now');
            INSERT INTO student_schedule_assignments VALUES(1,'S1',1,NULL,'now','now');
        ''')
        db.executescript(SCHEMA)
        migrate_scheduling_sections(db)
        section = db.execute(
            "SELECT id,section_code,status FROM class_sections WHERE offering_id=1"
        ).fetchone()
        self.assertEqual(section['section_code'], 'A')
        self.assertEqual(section['status'], 'published')
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM class_meetings WHERE section_id=?", (section['id'],)).fetchone()[0],
            3,
        )
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM student_section_assignments WHERE section_id=?", (section['id'],)).fetchone()[0],
            1,
        )
        self.assertEqual(db.execute("SELECT COUNT(*) FROM student_schedule_assignments").fetchone()[0], 1)
        db.close()


class TestScheduleSampleGenerator(unittest.TestCase):
    def test_generator_creates_sections_and_assignments_for_all_saved_students(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "samples.db"
            db = sqlite3.connect(database_path)
            db.row_factory = sqlite3.Row
            db.executescript(SCHEMA)
            db.execute(
                "INSERT INTO users(id,username,password_hash,role,full_name,email) "
                "VALUES(1,'chair','hash','chair','Chair','chair@test.local')"
            )
            db.execute(
                "INSERT INTO students(student_id,full_name,year_level) "
                "VALUES('S1','Sample One',1),('S2','Sample Two',1)"
            )
            db.execute(
                "INSERT INTO subjects(subject_code,title,units,year_level,semester) "
                "VALUES('SAMP1','Sample Subject',3,1,1)"
            )
            db.execute(
                "INSERT INTO academic_terms"
                "(id,academic_year,semester,start_date,end_date,status,created_by) "
                "VALUES(1,'2026-2027','First Semester','2026-08-01','2026-12-15','active',1)"
            )
            db.execute(
                "INSERT INTO subject_offerings"
                "(id,term_id,subject_code,color,status) "
                "VALUES(1,1,'SAMP1','#168bff','draft')"
            )
            db.commit()
            db.close()

            first = create_schedule_samples(database_path)
            second = create_schedule_samples(database_path)

            db = sqlite3.connect(database_path)
            db.row_factory = sqlite3.Row
            schedule_counts = {
                row["student_id"]: row["count"]
                for row in db.execute(
                    "SELECT student_id,count(*) count "
                    "FROM student_schedules GROUP BY student_id"
                )
            }
            self.assertEqual(set(schedule_counts), {"S1", "S2"})
            self.assertTrue(all(count == 1 for count in schedule_counts.values()))
            self.assertGreaterEqual(
                db.execute("SELECT COUNT(*) FROM student_schedule_meetings").fetchone()[0],
                2,
            )
            db.close()
            self.assertGreaterEqual(first["schedules_created"], 2)
            self.assertEqual(second["meetings_created"], 0)


class TestIndividualStudentSchedules(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        migrate_scheduling_sections(self.db)
        migrate_student_schedules(self.db)
        self.db.execute(
            "INSERT INTO users(id,username,password_hash,role,full_name,email) "
            "VALUES(1,'chair','hash','chair','Chair','chair@test.local')"
        )
        self.db.execute(
            "INSERT INTO students(student_id,full_name,year_level) "
            "VALUES('S1','Student One',1),('S2','Student Two',1)"
        )
        self.db.execute(
            "INSERT INTO subjects(subject_code,title,units,year_level,semester) "
            "VALUES('PROG1','Programming',3,1,1)"
        )
        self.db.execute(
            "INSERT INTO academic_terms"
            "(id,academic_year,semester,start_date,end_date,status,created_by) "
            "VALUES(1,'2026-2027','First Semester','2026-08-01','2026-12-15','active',1)"
        )
        self.db.commit()
        self.service = SchedulingService(self.db)
        self.schedule_id = self.service.ensure_student_schedule(
            'S1','2026-2027','First Semester',1
        )

    def tearDown(self):
        self.db.close()

    def test_weekend_meetings_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Monday through Friday'):
            self.service.create_student_meeting(
                self.schedule_id,'PROG1','Saturday','08:00','09:00','Room 1'
            )

    def test_partial_subject_cannot_be_published_but_draft_saves(self):
        self.service.create_student_meeting(
            self.schedule_id,'PROG1','Monday','08:00','10:00','Room 1','LEC','Instructor One'
        )
        self.service.save_student_schedule_draft(self.schedule_id)
        schedule = self.db.execute(
            "SELECT status FROM student_schedules WHERE id=?", (self.schedule_id,)
        ).fetchone()
        self.assertEqual(schedule['status'],'draft')
        with self.assertRaisesRegex(ValueError, 'only 120 minutes'):
            self.service.publish_student_schedule(self.schedule_id,1)

    def test_complete_schedule_can_publish_and_individual_schedules_are_independent(self):
        for day in ('Monday','Wednesday','Friday'):
            self.service.create_student_meeting(
                self.schedule_id,'PROG1',day,'08:00','09:00','Room 1','LEC','Instructor One'
            )
        schedule_b = self.service.ensure_student_schedule(
            'S2','2026-2027','First Semester',1
        )
        self.service.create_student_meeting(
            schedule_b,'PROG1','Tuesday','10:00','13:00','Room 2','LEC','Instructor Two'
        )
        self.service.publish_student_schedule(self.schedule_id,1)
        published = self.db.execute(
            "SELECT status FROM student_schedules WHERE id=?", (self.schedule_id,)
        ).fetchone()
        self.assertEqual(published['status'],'published')

    def test_student_timetable_overlaps_are_detected(self):
        self.db.execute(
            "INSERT INTO subjects(subject_code,title,units,year_level,semester) "
            "VALUES('MATH','Mathematics',3,1,1)"
        )
        self.db.commit()
        self.db.execute(
            "INSERT INTO student_schedule_meetings"
            "(schedule_id,subject_code,day_of_week,start_time,end_time,room) "
            "VALUES(?,?,?,?,?,?)",
            (self.schedule_id,'PROG1','Monday','08:00','09:00','Room 1'),
        )
        self.db.execute(
            "INSERT INTO student_schedule_meetings"
            "(schedule_id,subject_code,day_of_week,start_time,end_time,room) "
            "VALUES(?,?,?,?,?,?)",
            (self.schedule_id,'MATH','Monday','08:30','09:30','Room 2'),
        )
        self.db.commit()
        conflicts = self.service.student_schedule_conflicts(self.schedule_id)
        self.assertEqual(len(conflicts),1)
        self.assertEqual(conflicts[0]['day'],'Monday')

    def test_meeting_metadata_and_half_hour_positioning_are_persisted(self):
        meeting_id = self.service.create_student_meeting(
            self.schedule_id,
            'PROG1',
            'Monday',
            '13:30',
            '15:00',
            'Laboratory 1',
            'LAB',
            'Instructor One',
            '#d6719c',
        )
        meeting = self.db.execute(
            "SELECT * FROM student_schedule_meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        self.assertEqual(meeting["class_type"], "LAB")
        self.assertEqual(meeting["instructor"], "Instructor One")
        self.assertEqual(meeting["room"], "Laboratory 1")
        self.assertEqual(meeting["subject_color"], "#d6719c")

        from app import create_app
        app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test",
            "DATABASE_PATH": ":memory:",
        })
        with app.app_context():
            self.assertEqual(app.jinja_env.filters["time_minutes"]("13:30"), 810)
            self.assertEqual(app.jinja_env.filters["meeting_top"]("13:30"), 390)
            self.assertEqual(app.jinja_env.filters["meeting_height"](dict(meeting)), 90)

    def test_room_and_instructor_conflicts_across_students_are_rejected(self):
        first_schedule = self.schedule_id
        second_schedule = self.service.ensure_student_schedule(
            'S2','2026-2027','First Semester',1
        )
        self.service.create_student_meeting(
            first_schedule,'PROG1','Monday','08:00','09:00',
            'Room 1','LEC','Instructor One','#168bff'
        )
        with self.assertRaisesRegex(ValueError, 'room is already occupied'):
            self.service.create_student_meeting(
                second_schedule,'PROG1','Monday','08:30','09:30',
                'Room 1','LEC','Instructor Two','#168bff'
            )
        with self.assertRaisesRegex(ValueError, 'instructor is already assigned'):
            self.service.create_student_meeting(
                second_schedule,'PROG1','Monday','08:30','09:30',
                'Room 2','LEC','Instructor One','#168bff'
            )

    def test_missing_meeting_fields_are_reported_and_draft_save_persists(self):
        with self.assertRaisesRegex(ValueError, 'Instructor is required'):
            self.service.create_student_meeting(
                self.schedule_id,'PROG1','Monday','08:00','09:00',
                'Room 1','LEC','','#168bff'
            )
        meeting_id = self.service.create_student_meeting(
            self.schedule_id,'PROG1','Monday','08:00','09:00',
            'Room 1','LEC','Instructor One','#168bff'
        )
        self.service.save_student_schedule_draft(self.schedule_id)
        stored = self.db.execute(
            "SELECT class_type,instructor,room,subject_color "
            "FROM student_schedule_meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        self.assertEqual(stored["class_type"],"LEC")
        self.assertEqual(stored["instructor"],"Instructor One")
        self.assertEqual(stored["room"],"Room 1")
        self.assertEqual(stored["subject_color"],"#168bff")

    def test_apply_subject_color_persists_without_meetings_and_updates_all_blocks(self):
        self.service.update_subject_color(
            self.schedule_id,'PROG1','#05c21b'
        )
        meeting_id = self.service.create_student_meeting(
            self.schedule_id,'PROG1','Monday','08:00','09:00',
            'Room 1','LEC','Instructor One','#05c21b'
        )
        meeting = self.db.execute(
            "SELECT subject_color FROM student_schedule_meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        saved = self.db.execute(
            "SELECT subject_color FROM student_schedule_subjects "
            "WHERE schedule_id=? AND subject_code=?",
            (self.schedule_id,'PROG1'),
        ).fetchone()
        self.assertEqual(meeting["subject_color"],"#05c21b")
        self.assertEqual(saved["subject_color"],"#05c21b")


if __name__ == '__main__':
    unittest.main()

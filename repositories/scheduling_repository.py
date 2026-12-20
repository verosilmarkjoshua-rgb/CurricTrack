from models.database import get_db


class SchedulingRepository:
    def __init__(self, db=None):
        self.db = db or get_db()

    def list_terms(self):
        return self.db.execute(
            "SELECT * FROM academic_terms ORDER BY start_date DESC, academic_year DESC"
        ).fetchall()

    def get_term(self, term_id):
        return self.db.execute(
            "SELECT * FROM academic_terms WHERE id=?", (term_id,)
        ).fetchone()

    def list_offerings(self, term_id=None):
        query = (
            "SELECT o.*, s.title, s.units, s.year_level, s.semester, s.description "
            "FROM subject_offerings o "
            "JOIN subjects s ON s.subject_code=o.subject_code "
        )
        params = []
        if term_id is not None:
            query += "WHERE o.term_id=? "
            params.append(term_id)
        query += "ORDER BY s.subject_code"
        return self.db.execute(query, params).fetchall()

    def get_offering(self, offering_id):
        return self.db.execute(
            "SELECT o.*, s.title, s.units, s.year_level, s.semester, s.description "
            "FROM subject_offerings o JOIN subjects s ON s.subject_code=o.subject_code "
            "WHERE o.id=?", (offering_id,)
        ).fetchone()

    def list_sections(self, offering_id=None, term_id=None):
        query = (
            "SELECT cs.*, o.term_id, o.subject_code, o.color, o.status AS offering_status, "
            "s.title, s.units, s.year_level, s.semester, s.description "
            "FROM class_sections cs "
            "JOIN subject_offerings o ON o.id=cs.offering_id "
            "JOIN subjects s ON s.subject_code=o.subject_code "
        )
        params = []
        clauses = []
        if offering_id is not None:
            clauses.append("cs.offering_id=?")
            params.append(offering_id)
        if term_id is not None:
            clauses.append("o.term_id=?")
            params.append(term_id)
        if clauses:
            query += "WHERE " + " AND ".join(clauses) + " "
        query += "ORDER BY s.subject_code, cs.section_code COLLATE NOCASE"
        return self.db.execute(query, params).fetchall()

    def get_section(self, section_id):
        return self.db.execute(
            "SELECT cs.*, o.term_id, o.subject_code, o.color, o.status AS offering_status, "
            "s.title, s.units, s.year_level, s.semester, s.description "
            "FROM class_sections cs "
            "JOIN subject_offerings o ON o.id=cs.offering_id "
            "JOIN subjects s ON s.subject_code=o.subject_code "
            "WHERE cs.id=?", (section_id,)
        ).fetchone()

    def list_section_students(self, section_id):
        return self.db.execute(
            "SELECT s.student_id,s.full_name,s.program,s.year_level "
            "FROM student_section_assignments a "
            "JOIN students s ON s.student_id=a.student_id "
            "WHERE a.section_id=? ORDER BY s.full_name COLLATE NOCASE",
            (section_id,),
        ).fetchall()

    def list_meetings(self, offering_id=None, term_id=None, section_id=None):
        query = (
            "SELECT m.*, cs.id AS section_id, cs.section_code, "
            "cs.status AS section_status, o.term_id, o.subject_code, o.color, "
            "o.status AS offering_status, s.title, s.units, t.academic_year, t.semester "
            "FROM class_meetings m "
            "JOIN class_sections cs ON cs.id=m.section_id "
            "JOIN subject_offerings o ON o.id=cs.offering_id "
            "JOIN subjects s ON s.subject_code=o.subject_code "
            "JOIN academic_terms t ON t.id=o.term_id "
        )
        params = []
        clauses = []
        if offering_id is not None:
            clauses.append("cs.offering_id=?")
            params.append(offering_id)
        if section_id is not None:
            clauses.append("m.section_id=?")
            params.append(section_id)
        if term_id is not None:
            clauses.append("o.term_id=?")
            params.append(term_id)
        if clauses:
            query += "WHERE " + " AND ".join(clauses) + " "
        query += "ORDER BY CASE m.day_of_week "
        query += "WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3 "
        query += "WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 "
        query += "WHEN 'Sunday' THEN 7 END, m.start_time"
        return self.db.execute(query, params).fetchall()

    def list_assignments(self, student_id, term_id=None, published_only=False):
        query = (
            "SELECT a.*, cs.section_code, cs.status AS section_status, "
            "o.term_id, o.subject_code, o.color, o.status AS offering_status, "
            "s.title, s.units, s.year_level, s.semester "
            "FROM student_section_assignments a "
            "JOIN class_sections cs ON cs.id=a.section_id "
            "JOIN subject_offerings o ON o.id=cs.offering_id "
            "JOIN subjects s ON s.subject_code=o.subject_code "
            "WHERE a.student_id=? "
        )
        params = [student_id]
        if term_id is not None:
            query += "AND o.term_id=? "
            params.append(term_id)
        if published_only:
            query += "AND cs.status='published' "
        query += "ORDER BY s.subject_code"
        return self.db.execute(query, params).fetchall()

    def get_student_schedule(self, student_id, academic_year, semester):
        return self.db.execute(
            "SELECT * FROM student_schedules "
            "WHERE student_id=? AND academic_year=? AND semester=?",
            (student_id, academic_year, semester),
        ).fetchone()

    def list_student_schedule_meetings(self, schedule_id=None, student_id=None,
                                       academic_year=None, semester=None, published_only=False):
        query = (
            "SELECT m.*, s.status AS schedule_status, s.student_id, "
            "s.academic_year, s.semester, sub.title, sub.units "
            "FROM student_schedule_meetings m "
            "JOIN student_schedules s ON s.id=m.schedule_id "
            "JOIN subjects sub ON sub.subject_code=m.subject_code "
        )
        clauses = []
        params = []
        if schedule_id is not None:
            clauses.append("m.schedule_id=?")
            params.append(schedule_id)
        if student_id is not None:
            clauses.append("s.student_id=?")
            params.append(student_id)
        if academic_year is not None:
            clauses.append("s.academic_year=?")
            params.append(academic_year)
        if semester is not None:
            clauses.append("s.semester=?")
            params.append(semester)
        if published_only:
            clauses.append("s.status='published'")
        if clauses:
            query += "WHERE " + " AND ".join(clauses) + " "
        query += "ORDER BY CASE m.day_of_week "
        query += "WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3 "
        query += "WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 "
        query += "WHEN 'Sunday' THEN 7 END, m.start_time"
        return self.db.execute(query, params).fetchall()

    def get_schedule_subject_color(self, schedule_id, subject_code):
        row = self.db.execute(
            "SELECT subject_color FROM student_schedule_subjects "
            "WHERE schedule_id=? AND subject_code=?",
            (schedule_id, subject_code),
        ).fetchone()
        if row:
            return row["subject_color"]
        return "#168bff"

    def list_schedule_subject_colors(self, schedule_id):
        rows = self.db.execute(
            "SELECT subject_code,subject_color FROM student_schedule_subjects "
            "WHERE schedule_id=?",
            (schedule_id,),
        ).fetchall()
        return {row["subject_code"]: row["subject_color"] for row in rows}


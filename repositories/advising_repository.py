"""SQL access for advising-related records. Business rules belong in services."""

class AdvisingRepository:
    def __init__(self, db):
        self.db = db

    def list_subjects(self):
        return self.db.execute("SELECT * FROM subjects ORDER BY year_level, semester, subject_code").fetchall()

    def list_prerequisites(self, subject_code):
        return self.db.execute(
            "SELECT prerequisite_code FROM prerequisites WHERE subject_code=?", (subject_code,)
        ).fetchall()

    def list_enrollments(self, student_id):
        columns={row[1] for row in self.db.execute("PRAGMA table_info(enrollments)").fetchall()}
        if "imported_at" in columns:
            order="ORDER BY datetime(imported_at) DESC"+(", id DESC" if "id" in columns else "")
        elif "id" in columns:
            order="ORDER BY id DESC"
        else:
            order=""
        return self.db.execute(
            "SELECT * FROM enrollments WHERE student_id=? "+order, (student_id,)
        ).fetchall()

    def get_student_year(self, student_id):
        return self.db.execute(
            "SELECT year_level FROM students WHERE student_id=?", (student_id,)
        ).fetchone()

    def get_active_unit_total(self, student_id):
        return self.db.execute(
            "SELECT COALESCE(SUM(s.units),0) FROM enrollments e "
            "JOIN subjects s USING(subject_code) "
            "WHERE e.student_id=? AND e.status IN ('ongoing','enrolled')", (student_id,)
        ).fetchone()

    def save_advising_sheet(self, student_id, adviser_id, summary_json):
        return self.db.execute(
            "INSERT INTO advising_sheets(student_id,adviser_id,summary_json) VALUES(?,?,?)",
            (student_id, adviser_id, summary_json)
        )

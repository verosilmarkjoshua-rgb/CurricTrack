import json
from collections import OrderedDict
from models.database import get_db
from models.domain import evaluate_student, AcademicRecord, is_passing_grade
from repositories.advising_repository import AdvisingRepository

class AdvisingService:
    def __init__(self, db=None):
        self.db = db or get_db()
        self.repository = AdvisingRepository(self.db)

    def get_subjects(self):
        rows = self.repository.list_subjects()
        subjects = []
        for row in rows:
            item = dict(row)
            item["prerequisites"] = [r[0] for r in self.repository.list_prerequisites(item["subject_code"])]
            subjects.append(item)
        return subjects

    def get_enrollments(self, student_id):
        rows = self.repository.list_enrollments(student_id)
        return [AcademicRecord(r["student_id"], r["subject_code"], r["status"], r["grade"], r["term"]).to_dict() for r in rows]

    def _next_term(self, student_id, enrollments, subjects):
        """Choose the term after the latest term represented in the student's records.

        A student with no grade/enrollment history starts at semester 1 of their
        recorded year level. This keeps recommendations focused on one next term.
        """
        student = self.repository.get_student_year(student_id)
        year = int(student["year_level"] or 1) if student else 1
        subject_by_code = {item["subject_code"]: item for item in subjects}
        recorded_terms = [
            (int(subject_by_code[row["subject_code"]].get("year_level") or 1),
             int(subject_by_code[row["subject_code"]].get("semester") or 1))
            for row in enrollments
            if row["subject_code"] in subject_by_code and row["status"] != "not_taken"
        ]
        if recorded_terms:
            latest_year, latest_semester = max(recorded_terms)
            if latest_semester == 1:
                year, semester = latest_year, 2
            else:
                year, semester = latest_year + 1, 1
        else:
            semester = 1
        return {
            "year_level": year,
            "semester": semester,
            "label": f"{self._ordinal(year)} Year · {self._semester_label(semester)}",
        }

    def evaluate(self, student_id):
        subjects = self.get_subjects()
        enrollments = self.get_enrollments(student_id)
        result = evaluate_student(subjects, enrollments, student_id)
        all_subjects = {s["subject_code"]: s for s in subjects}
        result["completed_subjects"] = [all_subjects[c] for c in sorted(result["completed"]) if c in all_subjects]
        result["remaining_subjects"] = [all_subjects[c] for c in sorted(result["remaining"]) if c in all_subjects]
        current_codes = {row["subject_code"] for row in enrollments
                         if row["status"] in ("ongoing", "enrolled")}
        result["current_subjects"] = [all_subjects[c] for c in sorted(current_codes) if c in all_subjects]
        # Failed subjects remain outstanding and should be shown as retake requirements.
        failed_codes = {row["subject_code"] for row in enrollments
                        if row["status"] == "failed" or
                        (row.get("grade") is not None and str(row.get("grade")).strip() != ""
                         and not is_passing_grade(row.get("grade")))}
        result["retake_subjects"] = [all_subjects[c] for c in sorted(failed_codes)
                                     if c in all_subjects and c not in result["completed"]]

        # Restrict recommendations to the next curriculum term, not every future
        # term whose prerequisites happen to be satisfied.
        next_term = self._next_term(student_id, enrollments, subjects)
        result["next_term"] = next_term
        eligible_all = result["eligible"]
        result["eligible_all_terms"] = eligible_all
        next_term_subjects = [
            subject for subject in subjects
            if int(subject.get("year_level", 0)) == next_term["year_level"]
            and int(subject.get("semester", 0)) == next_term["semester"]
        ]
        active_codes = {row["subject_code"] for row in enrollments
                        if row["status"] in ("ongoing", "enrolled")}
        completed_codes = set(result["completed"])
        result["eligible"] = [
            subject for subject in next_term_subjects
            if subject["subject_code"] not in completed_codes
            and subject["subject_code"] not in active_codes
            and set(subject.get("prerequisites", [])).issubset(completed_codes)
        ]
        # Subjects in the upcoming term that cannot be taken yet are shown
        # separately with the exact prerequisite(s) the student still needs.
        result["blocked_subjects"] = []
        for subject in next_term_subjects:
            code = subject["subject_code"]
            if code in completed_codes or code in active_codes:
                continue
            missing = sorted(set(subject.get("prerequisites", [])) - completed_codes)
            if missing:
                result["blocked_subjects"].append({**subject, "missing_prerequisites": missing})
        total_units = sum(float(subject.get("units", 0) or 0) for subject in result["eligible"])
        result["eligible_by_term"] = ([{
            **next_term,
            "subjects": result["eligible"],
            "total_units": total_units,
        }] if result["eligible"] else [])
        return result

    @staticmethod
    def _ordinal(number):
        return {1: "First", 2: "Second", 3: "Third", 4: "Fourth"}.get(number, f"Year {number}")

    @staticmethod
    def _semester_label(number):
        return {1: "First Semester", 2: "Second Semester", 3: "Summer"}.get(number, f"Semester {number}")

    def unit_load(self, student_id, max_units=None):
        if max_units is None:
            from flask import current_app, has_app_context
            max_units = current_app.config.get("MAX_UNITS_PER_TERM", 15) if has_app_context() else 15
        row = self.repository.get_active_unit_total(student_id)
        total = float(row[0])
        return {"units": total, "max_units": max_units, "within_limit": total <= max_units, "remaining_units": max(0, max_units-total)}

    def save_advising_sheet(self, student_id, adviser_id):
        result = self.evaluate(student_id)
        load = self.unit_load(student_id)
        payload = {"completed": sorted(result["completed"]), "remaining": sorted(result["remaining"]),
                   "eligible": [s["subject_code"] for s in result["eligible"]], "unit_load": load}
        cur = self.repository.save_advising_sheet(student_id, adviser_id, json.dumps(payload))
        self.db.commit()
        return cur.lastrowid, payload

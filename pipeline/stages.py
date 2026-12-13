import csv
import time
from abc import ABC, abstractmethod
from pathlib import Path
from models.domain import is_passing_grade

class PipelineError(Exception):
    pass

class PipelineStage(ABC):
    name = "Base"
    def run(self, data):
        started = time.perf_counter()
        output = self.process(data)
        return output, round((time.perf_counter()-started)*1000, 2)
    @abstractmethod
    def process(self, data):
        raise NotImplementedError

class AcquireStage(PipelineStage):
    name = "Acquire"
    def __init__(self, source): self.source = Path(source)
    def process(self, _data=None):
        if not self.source.exists(): raise PipelineError(f"Input file not found: {self.source}")
        handle = self.source.open(newline="", encoding="utf-8-sig")
        try:
            reader = csv.DictReader(handle)
            rows = list(reader)
        except csv.Error as exc:
            raise PipelineError("The uploaded CSV could not be read") from exc
        else:
            return rows
        finally:
            handle.close()

class ValidateStage(PipelineStage):
    name = "Validate"
    required = {"student_id", "subject_code", "status", "grade", "term"}
    def process(self, data):
        if not isinstance(data, list): raise TypeError("Pipeline input must be a list")
        valid, rejected = [], []
        for line, row in enumerate(data, start=2):
            missing = self.required - set(row)
            if missing: rejected.append({"line": line, "reason": f"Missing columns: {sorted(missing)}"}); continue
            if not row["student_id"].strip() or not row["subject_code"].strip():
                rejected.append({"line": line, "reason": "Student ID and subject code are required"}); continue
            status = str(row.get("status", "")).strip().lower()
            if status not in {"completed", "ongoing", "enrolled", "not_taken", "failed"}:
                rejected.append({"line": line, "reason": "Status must be completed, failed, ongoing, enrolled, or not_taken"}); continue
            grade_text = str(row.get("grade", "")).strip()
            grade = None
            if grade_text:
                try:
                    grade = float(grade_text)
                    if not 1 <= grade <= 5: raise ValueError
                except ValueError:
                    rejected.append({"line": line, "reason": "Grade must be numeric from 1.00 to 5.00"}); continue
            if status in {"completed", "failed"} and grade is None:
                rejected.append({"line": line, "reason": f"A final grade is required when status is {status}"}); continue
            if status == "completed" and grade is not None and grade > 3.00:
                rejected.append({"line": line, "reason": "A grade above 3.00 is failing; use status=failed"}); continue
            if status == "failed" and grade is not None and grade <= 3.00:
                rejected.append({"line": line, "reason": "A grade of 3.00 or lower is passing; use status=completed"}); continue
            normalized = dict(row)
            normalized["status"] = status
            normalized["grade"] = grade_text
            valid.append(normalized)
        return {"valid": valid, "rejected": rejected}

class CleanStage(PipelineStage):
    name = "Clean"
    def process(self, data):
        seen, cleaned = set(), []
        for row in data["valid"]:
            item = {k: str(v).strip() for k, v in row.items()}
            key = (item["student_id"], item["subject_code"], item["term"])
            if key in seen: continue
            seen.add(key)
            item["grade"] = float(item["grade"]) if item["grade"] else None
            item["status"] = item["status"].lower()
            cleaned.append(item)
        return {"records": cleaned, "rejected": data["rejected"]}

class ProcessStage(PipelineStage):
    name = "Process"
    def process(self, data):
        for row in data["records"]:
            row["is_passing"] = bool(row["status"] == "completed" and is_passing_grade(row["grade"]))
        return data

class StoreStage(PipelineStage):
    name = "Store"
    def __init__(self, db): self.db = db
    def process(self, data):
        inserted = 0
        for row in data["records"]:
            student = self.db.execute("SELECT 1 FROM students WHERE student_id=?", (row["student_id"],)).fetchone()
            subject = self.db.execute("SELECT 1 FROM subjects WHERE subject_code=?", (row["subject_code"],)).fetchone()
            if not student or not subject:
                data["rejected"].append({"line": "database", "reason": f"Unknown student or subject: {row['student_id']} / {row['subject_code']}"})
                continue
            exists = self.db.execute("SELECT 1 FROM enrollments WHERE student_id=? AND subject_code=? AND term=?",
                                     (row["student_id"], row["subject_code"], row["term"])).fetchone()
            if exists:
                data["rejected"].append({"line": "database", "reason": f"Duplicate existing record: {row['student_id']} / {row['subject_code']} / {row['term']}"})
                continue
            self.db.execute("INSERT INTO enrollments(student_id,subject_code,status,grade,term) VALUES(?,?,?,?,?)",
                            (row["student_id"], row["subject_code"], row["status"], row["grade"], row["term"]))
            inserted += 1
        self.db.commit()
        data["inserted"] = inserted
        return data

class ServeStage(PipelineStage):
    name = "Serve"
    def process(self, data):
        return {"imported": data.get("inserted", 0), "rejected": data["rejected"], "records": data["records"]}

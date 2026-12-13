from dataclasses import dataclass, field
from typing import Iterable

PASSING_GRADE = 3.00

@dataclass
class Student:
    student_id: str
    full_name: str
    program: str = "BS Information Technology"
    year_level: int = 1

    def display_name(self) -> str:
        return self.full_name.strip().title()

@dataclass
class Subject:
    subject_code: str
    title: str
    units: float
    year_level: int
    semester: int
    prerequisites: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self):
        if self.units <= 0:
            raise ValueError("Subject units must be greater than zero")
        if self.semester not in (1, 2, 3):
            raise ValueError("Semester must be 1, 2, or 3")

class PrerequisiteResolver:
    """Uses sets for membership and recursion to walk prerequisite chains."""
    def __init__(self, subjects: Iterable[dict]):
        self.subjects = {s["subject_code"]: s for s in subjects}

    def dependency_tree(self, subject_code: str, visited=None) -> list[str]:
        visited = set() if visited is None else visited
        if subject_code in visited or subject_code not in self.subjects:
            return []
        visited.add(subject_code)
        result = []
        for prerequisite in self.subjects[subject_code].get("prerequisites", []):
            result.extend(self.dependency_tree(prerequisite, visited))
            if prerequisite not in result:
                result.append(prerequisite)
        return result


class AcademicRecord:
    """Encapsulated enrollment record used by the advising service.

    _grade is protected by convention; __student_id is name-mangled/private.
    """
    def __init__(self, student_id: str, subject_code: str, status: str, grade=None, term=""):
        self.__student_id = student_id
        self.subject_code = subject_code
        self.status = status
        self._grade = grade
        self.term = term

    def student_id(self) -> str:
        return self.__student_id

    def to_dict(self) -> dict:
        return {"student_id": self.student_id(), "subject_code": self.subject_code,
                "status": self.status, "grade": self._grade, "term": self.term}


def is_passing_grade(grade) -> bool:
    """Institutional scale: 1.00 is best; 3.00 is the minimum passing grade."""
    if grade is None or str(grade).strip() == "":
        return False
    try:
        value = float(grade)
    except (TypeError, ValueError):
        return False
    return 0 < value <= PASSING_GRADE


def evaluate_student(subjects: list[dict], enrollments: list[dict], student_id: str) -> dict:
    completed = {
        row["subject_code"] for row in enrollments
        if row["student_id"] == student_id
        and row["status"] == "completed" and is_passing_grade(row.get("grade"))
    }
    subject_codes = {s["subject_code"] for s in subjects}
    remaining = subject_codes - completed
    eligible = []
    for subject in subjects:
        code = subject["subject_code"]
        prereqs = set(subject.get("prerequisites", []))
        already_active = any(e["student_id"] == student_id and e["subject_code"] == code
                             and e["status"] in ("ongoing", "enrolled") for e in enrollments)
        if code not in completed and not already_active and prereqs.issubset(completed):
            eligible.append(subject)
    return {"completed": completed, "remaining": remaining, "eligible": eligible}

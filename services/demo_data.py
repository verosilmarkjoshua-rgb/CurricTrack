"""Pure helpers for the fictional academic records used by the manual demo seed."""


def build_seed_enrollment_records(subjects, students):
    terms = {
        (year, semester): [
            subject
            for subject in subjects
            if subject["year_level"] == year and subject["semester"] == semester
        ]
        for year in range(1, 5)
        for semester in (1, 2)
    }
    failure_map = {
        "26-LN-0004": {"LN01_CC102"},
        "26-LN-0007": {"LN01_CC301"},
        "26-LN-0009": {"LN01_CC401", "LN01_CC503"},
    }
    records = []

    def add_record(student_id, subject, term, grade):
        grade = float(grade)
        records.append(
            {
                "student_id": student_id,
                "subject_code": subject["subject_code"],
                "status": "failed" if grade > 3.00 else "completed",
                "grade": grade,
                "term": term,
            }
        )

    for index, (year_level, student_id, _full_name) in enumerate(students, 1):
        for year in range(1, year_level):
            for semester in (1, 2):
                for subject in terms[(year, semester)]:
                    code = subject["subject_code"]
                    grade = (
                        5.00
                        if code in failure_map.get(student_id, set())
                        else [1.75, 2.00, 2.25, 2.50, 3.00][(index + len(code)) % 5]
                    )
                    add_record(
                        student_id,
                        subject,
                        f"SY2025-2026-Y{year}-S{semester}",
                        grade,
                    )

    for student_id, failed_codes, term in (
        ("26-LN-0005", {"LN01_CC301", "LN01_CC302"}, "SY2025-2026-Y2-S1"),
        ("26-LN-0006", {"LN01_CC501", "LN01_CC503"}, "SY2025-2026-Y3-S1"),
    ):
        year, semester = (2, 1) if student_id == "26-LN-0005" else (3, 1)
        for subject in terms[(year, semester)]:
            grade = 5.00 if subject["subject_code"] in failed_codes else 2.25
            add_record(student_id, subject, term, grade)

    return records

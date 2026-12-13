import csv
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class SampleCurriculumTests(unittest.TestCase):
    def test_has_40_subjects_across_eight_terms(self):
        with (ROOT / "data/raw/sample_curriculum.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 40)
        terms = {(int(r["year_level"]), int(r["semester"])) for r in rows}
        self.assertEqual(len(terms), 8)
        self.assertEqual(terms, {(y, s) for y in range(1, 5) for s in (1, 2)})

    def test_each_term_has_three_it_and_two_gen_ed_subjects(self):
        with (ROOT / "data/raw/sample_curriculum.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for year in range(1, 5):
            for semester in (1, 2):
                term = [r for r in rows if int(r["year_level"]) == year and int(r["semester"]) == semester]
                self.assertEqual(sum(r["category"] == "IT" for r in term), 3)
                self.assertEqual(sum(r["category"] == "General Education" for r in term), 2)

    def test_sample_grade_history_has_only_ten_students(self):
        with (ROOT / "data/raw/grade_history.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertLessEqual(len({r["student_id"] for r in rows}), 10)

if __name__ == "__main__":
    unittest.main()

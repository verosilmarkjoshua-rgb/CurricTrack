import tempfile
import unittest

from app import create_app


class TestArchitecturePage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "DATABASE_PATH": self.tmp.name + "/architecture.db",
                "DEMO_ACCOUNTS_ENABLED": False,
            }
        )
        self.client = self.app.test_client()

    def test_architecture_page_describes_implemented_system(self):
        response = self.client.get("/architecture")

        self.assertEqual(response.status_code, 200)
        for expected in (
            b"CurricTrack \xe2\x80\x93 Curriculum Tracking and Academic Advising System",
            b"AdvisingService",
            b"Acquire",
            b"Validate",
            b"Clean",
            b"Process",
            b"Store",
            b"Serve",
            b"greater than 0 and at most 3.00",
            b"ReportLab",
            b"students",
            b"subjects",
            b"prerequisites",
            b"enrollments",
            b"eligibility_results",
            b"advising_sheets",
            b"pipeline_runs",
            b"pipeline_stage_logs",
            b"DEMO_ACCOUNTS_ENABLED",
            b"/var/data/curriculum_advisor.db",
            b"Runtime unverified",
            b"live service",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, response.data)

    def test_architecture_page_does_not_expose_demo_password_or_secrets(self):
        response = self.client.get("/architecture")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"DemoPass123!", response.data)
        self.assertNotIn(b"SECRET_KEY=", response.data)

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "development-only-change-me")
    DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "instance" / "curriculum_advisor.db"))
    CURRICULUM_INIT_ENABLED = os.getenv("CURRICULUM_INIT_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    DEMO_ACCOUNTS_ENABLED = os.getenv("DEMO_ACCOUNTS_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    DEMO_DATA_ENABLED = os.getenv("DEMO_DATA_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024
    # Demo curriculum: five 3-unit subjects per term. Confirm the real institutional limit.
    MAX_UNITS_PER_TERM = int(os.getenv("MAX_UNITS_PER_TERM", "15"))
    TERM_CALENDAR_COUNTRY = os.getenv("TERM_CALENDAR_COUNTRY", "PH")

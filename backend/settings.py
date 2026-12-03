import os
from pathlib import Path
from datetime import datetime, timezone, timedelta, date
from calendar import monthrange
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
MODE = os.getenv("DATA_MODE", "demo")
SCOPE = os.getenv("PLANNER_SCOPE", "both")
if MODE not in {"live", "demo"} or SCOPE not in {"both", "savings", "housing"}:
    raise ValueError("DATA_MODE 또는 PLANNER_SCOPE 설정을 확인하세요.")
LIMIT = max(0, min(5, int(os.getenv("MAX_REPLANS", "2"))))
DB = Path(os.getenv("PLANNER_DB", str(ROOT / "data" / "planner.sqlite3")))
REGIONS = {"대전 유성구":"30200","대전 서구":"30170","대전 중구":"30140","대전 동구":"30110","대전 대덕구":"30230"}

def today():
    return datetime.now(timezone(timedelta(hours=9))).date()
def plus_month(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month+1, min(day.day, monthrange(year, month+1)[1]))

WORKER_MODEL_ENABLED = os.getenv("WORKER_MODEL_ENABLED", "1") == "1"

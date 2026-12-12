import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB = ROOT / "test_sikatenders.db"
if DB.exists():
    DB.unlink()
os.environ["SIKA_DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["SIKA_ANALYZER_MODE"] = "rules"

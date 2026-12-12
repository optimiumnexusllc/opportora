import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB = ROOT / "test_opportora.db"
if DB.exists():
    DB.unlink()
os.environ["OPP_DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["OPP_ANALYZER_MODE"] = "rules"

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.security import limiter

    limiter()._mem.clear()
    yield


@pytest.fixture(autouse=True, scope="session")
def _schema():
    from app.db import init_db

    init_db()  # chaque fichier de tests peut aussi être lancé seul

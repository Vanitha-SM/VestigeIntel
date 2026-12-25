import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def temp_db(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("VESTIGE_DB", os.path.join(d, "test.db"))
    monkeypatch.setenv("VESTIGE_DATA_DIR", d)
    yield d

import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def no_real_model():
    """Tests never talk to a model that happens to run on this computer; those that need one supply its answer."""
    from vestige import llm
    def offline(*a, **k):
        raise ConnectionRefusedError("no model in tests")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(llm, "_request", offline)
        yield


@pytest.fixture()
def temp_db(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("VESTIGE_DB", os.path.join(d, "test.db"))
    monkeypatch.setenv("VESTIGE_DATA_DIR", d)
    yield d

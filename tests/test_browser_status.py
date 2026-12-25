"""The dashboard must not report screenshots as working unless the browser really starts."""
import json

import pytest

from vestige import capture, config


@pytest.fixture(autouse=True)
def fresh_check(monkeypatch):
    monkeypatch.setattr(capture, "_browser_check", {"at": 0.0, "result": None})


def test_missing_browser_build_is_reported_with_the_fix(monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")

    def fail(self, **kw):
        raise RuntimeError("BrowserType.launch: Executable doesn't exist at C:/x/chrome.exe")
    monkeypatch.setattr(sync_api.BrowserType, "launch", fail)
    status = capture.browser_status()
    assert status["available"] is False
    assert "playwright install chromium" in status["reason"]


def test_working_result_is_remembered_and_failure_is_retried(monkeypatch):
    answers = ["did not start", None]
    monkeypatch.setattr(capture, "_launch_test", lambda: answers.pop(0))
    assert capture.browser_status()["available"] is False
    assert capture.browser_status()["available"] is False      # within the retry window: not launched again
    assert len(answers) == 1
    assert capture.browser_status(retry_after=0) == {"available": True, "reason": None}
    assert capture.browser_status(retry_after=0)["available"] is True and not answers


def test_switched_off_in_settings_is_not_reported_as_working(monkeypatch):
    s = json.loads(json.dumps(config.settings()))
    s["planner"]["use_browser_screenshots"] = False
    monkeypatch.setattr(config, "settings", lambda: s)
    monkeypatch.setattr(capture, "_launch_test", lambda: pytest.fail("must not launch"))
    assert capture.browser_status()["reason"] == "switched off in settings"

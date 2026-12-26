"""The menu must reach every screen officers need."""
import re
from pathlib import Path

WEB = Path(__file__).parent.parent / "web"


def test_every_main_screen_is_in_the_menu():
    menu = re.search(r'<nav id="nav">(.*?)</nav>', (WEB / "index.html").read_text(encoding="utf-8"), re.S).group(1)
    assert re.findall(r'href="#/(\w+)"', menu) == ["dashboard", "queue", "campaigns", "complaints", "ownership", "intel", "monitor", "notices", "records", "admin"]
    assert re.findall(r"<i>(\d+)</i>", menu) == [f"{n:02}" for n in range(1, 11)]

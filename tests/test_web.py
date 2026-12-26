"""The menu must reach every screen officers need, and the interface must work without the internet."""
import re
from pathlib import Path

WEB = Path(__file__).parent.parent / "web"
SCREENS = ["dashboard", "queue", "campaigns", "complaints", "ownership", "intel", "monitor", "notices", "records", "audit", "admin"]


def _read(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def test_every_main_screen_is_in_the_menu():
    menu = re.search(r'<nav id="nav"[^>]*>(.*?)</nav>', _read("index.html"), re.S).group(1)
    assert re.findall(r'href="#/(\w+)"', menu) == SCREENS


def test_every_menu_link_has_a_screen_and_an_icon():
    routes = re.search(r"const ROUTES = \{(.*?)\};", _read("app.js"), re.S).group(1)
    icons = re.search(r"const ICONS = \{(.*?)\};", _read("ui.js"), re.S).group(1)
    for screen in SCREENS:
        assert re.search(rf"\b{screen}: view\w+", routes), screen
        assert re.search(rf"\b{screen}: \"", icons), screen


def test_the_page_loads_only_its_own_files():
    page = _read("index.html")
    files = re.findall(r'<(?:script|link)[^>]*(?:src|href)="([^"]+)"', page)
    local = [f.split("?")[0] for f in files if not f.startswith("data:")]
    assert local == ["styles.css", "ui.js", "graph.js", "app.js"] and all((WEB / f).exists() for f in local)
    assert not re.search(r"@import|url\(\s*['\"]?https?:", _read("styles.css"))

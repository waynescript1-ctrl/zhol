"""Установка как приложение (PWA): манифест, иконки, service worker, ссылки со страниц."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PWA_FILES = ["manifest.webmanifest", "sw.js", "pwa.js"]
API_PATHS = ["/courses", "/class/check", "/tutor", "/demo"]


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def _manifest():
    return json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))


def _png_size(path: Path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def _assets():
    src = (WEB / "sw.js").read_text(encoding="utf-8")
    block = re.search(r"const ASSETS = \[(.*?)\];", src, re.S).group(1)
    return re.findall(r"'([^']+)'", block)


def test_manifest_fields():
    m = _manifest()
    assert m["name"] == "Жол"
    assert m["short_name"]
    assert m["start_url"] == "/web/practice.html"
    assert m["display"] == "standalone"
    assert m["scope"] == "/web/"
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", m["theme_color"])
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", m["background_color"])
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    assert m["background_color"].lower() in css.lower()


def test_icons_exist_with_declared_size():
    icons = _manifest()["icons"]
    sizes = {i["sizes"] for i in icons}
    assert {"192x192", "512x512"} <= sizes
    for i in icons:
        p = WEB / i["src"].removeprefix("/web/")
        assert p.is_file(), i["src"]
        w, h = i["sizes"].split("x")
        assert _png_size(p) == (int(w), int(h))


def test_sw_does_not_cache_api():
    assets = _assets()
    assert assets
    for a in assets:
        assert a.startswith("/web/"), a
        for api in API_PATHS:
            assert not a.startswith(api), a
    src = (WEB / "sw.js").read_text(encoding="utf-8")
    # перехватываются только GET-запросы из списка статики
    assert "req.method !== 'GET'" in src and "ASSETS.indexOf" in src


def test_sw_assets_exist_and_pages_cached():
    for a in _assets():
        assert (ROOT / a.lstrip("/")).is_file(), a
    assert {"/web/teacher.html", "/web/practice.html", "/web/teacher.demo.csv"} <= set(_assets())


@pytest.mark.parametrize("page", ["teacher.html", "practice.html"])
def test_pages_link_manifest_and_register_sw(page):
    html = (WEB / page).read_text(encoding="utf-8")
    assert '<link rel="manifest" href="/web/manifest.webmanifest">' in html
    assert '/web/pwa.js' in html
    assert "register('/web/sw.js', { scope: '/web/' })" in (WEB / "pwa.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", PWA_FILES)
def test_no_external_urls(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert not re.search(r"https?://|//cdn|@import", text), name


def test_served(client):
    for path in ["/web/manifest.webmanifest", "/web/sw.js", "/web/pwa.js",
                 "/web/icons/icon-192.png", "/web/icons/icon-512.png"]:
        assert client.get(path).status_code == 200, path

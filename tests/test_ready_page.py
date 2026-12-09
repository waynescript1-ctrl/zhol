"""Страница «Готовность к показу» (web/ready.html): в офлайн-кэше, без внешних адресов, ru/kk."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
FILES = ["ready.html", "ready.js", "ready.css"]


def _assets():
    src = (WEB / "sw.js").read_text(encoding="utf-8")
    block = re.search(r"const ASSETS = \[(.*?)\];", src, re.S).group(1)
    return re.findall(r"'([^']+)'", block)


def _dict(lang: str) -> set[str]:
    js = (WEB / "ready.js").read_text(encoding="utf-8")
    start = js.index(f"    {lang}: {{\n")
    end = js.index("\n    }", start)
    return set(re.findall(r"^\s{6}(\w+):", js[start:end], re.M)) | set(
        re.findall(r",\s*(\w+):\s*'", js[start:end]))


@pytest.mark.parametrize("name", FILES)
def test_files_cached_by_service_worker(name):
    assert (WEB / name).is_file()
    assert f"/web/{name}" in _assets()


@pytest.mark.parametrize("name", FILES)
def test_no_external_urls(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert not re.search(r"https?://|//cdn|@import", text), name


def test_ru_kk_keys_match():
    ru, kk = _dict("ru"), _dict("kk")
    assert len(ru) > 40
    assert ru == kk, sorted(ru ^ kk)


def test_page_wiring():
    html = (WEB / "ready.html").read_text(encoding="utf-8")
    for src in ["/web/phrases.js", "/web/theme.js", "/web/ready.js", "/web/pwa.js",
                "/web/shell.css", "/web/ready.css", "/web/manifest.webmanifest"]:
        assert src in html, src
    assert html.index("/web/phrases.js") < html.index("/web/ready.js")
    js = (WEB / "ready.js").read_text(encoding="utf-8")
    # проверки идут только по существующим маршрутам этого сервера
    for route in ["'/health'", "'/demo/info'", "'/demo/samples'", "'/demo/tutor'"]:
        assert route in js, route
    assert "correct_answer" in js and "caches.keys()" in js and "PerformanceObserver" in js
    for key in ["sum_ok", "sum_bad", "again"]:
        assert re.search(rf"\b{key}:", js), key


def test_routes_served():
    from fastapi.testclient import TestClient

    from app.server import app
    with TestClient(app) as c:
        for path in ["/web/ready.html", "/web/ready.js", "/web/ready.css", "/health", "/demo/info", "/demo/samples"]:
            assert c.get(path).status_code == 200, path
        samples = c.get("/demo/samples").json()
        assert samples and all("correct_answer" not in s for s in samples)


def test_ready_nav_fits_phone_and_fades_when_narrower():
    """ready.html на 360 px: три ссылки помещаются в строку (плотнее, шрифт не мельче 12 px),
    а на экране ещё уже край строки гаснет, как в кабинете (web/phone.css)."""
    import re

    html = (ROOT / "web" / "ready.html").read_text(encoding="utf-8")
    assert '<nav class="nav nav-fit"' in html
    css = (ROOT / "web" / "phone.css").read_text(encoding="utf-8")
    block = css[css.index(".topbar .nav.nav-fit {"):]
    block = block[: block.index("}")]
    assert "mask-image: linear-gradient(to right" in block
    size = re.search(r"\.topbar \.nav\.nav-fit a \{ font-size: (\d+)px; \}", css)
    assert size and int(size.group(1)) >= 12

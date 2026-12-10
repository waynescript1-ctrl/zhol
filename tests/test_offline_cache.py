"""Офлайн-кэш service worker (web/sw.js): список ASSETS полон и не содержит лишнего.

Без сети и без браузера: читаются только файлы web/.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PAGES = ["index.html", "practice.html", "teacher.html", "ready.html", "poll.html"]
# нужны не по тегу в HTML: манифест и его иконки (установка), демо-данные кабинета (fetch по кнопке)
NOT_FROM_TAGS = {"/web/manifest.webmanifest", "/web/icons/icon-192.png", "/web/icons/icon-512.png",
                 "/web/teacher.demo.csv", "/web/teacher.demo.lessons.json"}


def _sw() -> str:
    return (WEB / "sw.js").read_text(encoding="utf-8")


def _assets() -> list[str]:
    block = re.search(r"const ASSETS = \[(.*?)\];", _sw(), re.S).group(1)
    return re.findall(r"'([^']+)'", block)


def _page_refs(page: str) -> set[str]:
    html = (WEB / page).read_text(encoding="utf-8")
    refs = re.findall(r'<script[^>]*\ssrc="([^"]+)"', html)
    refs += re.findall(r'<link[^>]*\shref="([^"]+)"', html)
    return {r for r in refs if not r.startswith("data:")}


def test_assets_exist_on_disk_and_unique():
    a = _assets()
    assert len(a) == len(set(a)), "повтор в ASSETS"
    assert "/" in a, "главная по адресу / должна открываться без сервера"
    for path in a:
        if path == "/":  # сервер отдаёт по корню web/index.html (app/demo.py)
            continue
        assert path.startswith("/web/"), path
        assert (ROOT / path.lstrip("/")).is_file(), path


@pytest.mark.parametrize("page", PAGES)
def test_page_tags_are_cached(page):
    assets = set(_assets())
    assert "/web/" + page in assets
    missing = sorted(_page_refs(page) - assets)
    assert not missing, f"{page}: нет в ASSETS {missing}"


@pytest.mark.parametrize("page", PAGES)
def test_page_tags_are_local(page):
    for ref in _page_refs(page):
        assert ref.startswith("/web/"), f"{page}: {ref}"


def test_no_extra_assets():
    used = set(NOT_FROM_TAGS) | {"/"}
    for page in PAGES:
        used |= {"/web/" + page} | _page_refs(page)
    extra = sorted(set(_assets()) - used)
    assert not extra, f"в ASSETS лишнее: {extra}"


def test_demo_data_still_fetched_by_cabinet():
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    for name in ("teacher.demo.csv", "teacher.demo.lessons.json"):
        assert name in js, name

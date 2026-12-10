"""Офлайн-кэш service worker (web/sw.js): список ASSETS полон и не содержит лишнего.

Полнота считается по тегам каждой офлайн-страницы и по тому, что подключённые файлы
загружают сами (fetch/import в JS, url() в CSS, иконки манифеста). Каждая страница сама
регистрирует service worker: первый визит может быть прямо на неё.

Без сети и без браузера: читаются только файлы web/.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PAGES = ["index.html", "practice.html", "teacher.html", "ready.html", "poll.html"]


def _sw() -> str:
    return (WEB / "sw.js").read_text(encoding="utf-8")


def _assets() -> list[str]:
    block = re.search(r"const ASSETS = \[(.*?)\];", _sw(), re.S).group(1)
    return re.findall(r"'([^']+)'", block)


def _page_refs(page: str) -> set[str]:
    html = (WEB / page).read_text(encoding="utf-8")
    refs = re.findall(r'<script[^>]*\ssrc="([^"]+)"', html)
    refs += re.findall(r'<link[^>]*\shref="([^"]+)"', html)
    refs += re.findall(r'<img[^>]*\ssrc="([^"]+)"', html)
    return {r for r in refs if not r.startswith("data:")}


def _code_refs(path: str) -> set[str]:
    """Файлы /web/, которые подключённый скрипт, стиль или манифест загружает сам:
    fetch('/web/…'), import('/web/…'), url(/web/…) в CSS, иконки манифеста."""
    text = (ROOT / path.lstrip("/")).read_text(encoding="utf-8")
    if path.endswith(".webmanifest"):
        return {i["src"] for i in json.loads(text).get("icons", [])}
    found = set()
    for m in re.finditer(r"""(fetch|import)\(\s*['"`](/web/[^'"`?#]+)""", text):
        found.add(m.group(2))
    if path.endswith(".css"):
        found |= {u for u in re.findall(r"""url\(\s*['"]?([^'")]+)""", text) if not u.startswith("data:")}
    return found


def _offline_refs(page: str) -> set[str]:
    """Всё, что нужно странице без сервера: теги HTML и то, что они загружают сами."""
    refs = _page_refs(page)
    return refs | set().union(*(_code_refs(r) for r in refs if r.startswith("/web/")))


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
    missing = sorted(_offline_refs(page) - assets)
    assert not missing, f"{page}: нет в ASSETS {missing}"


@pytest.mark.parametrize("page", PAGES)
def test_page_registers_sw_and_links_manifest(page):
    # иначе первый визит прямо на эту страницу не ставит service worker и без сервера она не откроется
    refs = _page_refs(page)
    assert "/web/pwa.js" in refs, f"{page}: нет /web/pwa.js"
    assert "/web/manifest.webmanifest" in refs, f"{page}: нет манифеста"


def test_code_refs_found():
    # проверка выше видит загрузки из кода: демо-данные кабинета и иконки манифеста
    assert {"/web/teacher.demo.csv", "/web/teacher.demo.lessons.json"} <= _offline_refs("teacher.html")
    assert {"/web/icons/icon-192.png", "/web/icons/icon-512.png"} <= _offline_refs("practice.html")


@pytest.mark.parametrize("page", PAGES)
def test_page_tags_are_local(page):
    for ref in _offline_refs(page):
        assert ref.startswith("/web/"), f"{page}: {ref}"


def test_no_extra_assets():
    used = {"/"}
    for page in PAGES:
        used |= {"/web/" + page} | _offline_refs(page)
    extra = sorted(set(_assets()) - used)
    assert not extra, f"в ASSETS лишнее: {extra}"


def test_demo_data_still_fetched_by_cabinet():
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    for name in ("teacher.demo.csv", "teacher.demo.lessons.json"):
        assert name in js, name

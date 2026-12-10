"""Пять страниц «Жол» — один продукт: главная, кабинет учителя, тренажёр, «Вопрос классу», «Готовность».

Без сети и без браузера: читаются только файлы web/. В шапке каждой страницы — одна и та же
SVG-метка «Жол», ссылки на соседние разделы, кнопка темы и переключатель Рус/Қаз.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PAGES = ["index.html", "teacher.html", "practice.html", "poll.html", "ready.html"]
# главная открывается по адресу «/», остальные страницы ведут на неё
LINKS = {
    "index.html": ["/web/practice.html", "/web/teacher.html"],
    "teacher.html": ["/", "/web/practice.html"],
    "practice.html": ["/", "/web/teacher.html"],
    "poll.html": ["/", "/web/practice.html", "/web/teacher.html"],
    "ready.html": ["/", "/web/practice.html", "/web/teacher.html"],
}
MARK_RE = re.compile(r'<span class="brand-mark" aria-hidden="true">(<svg .*?</svg>)</span>', re.S)


def _html(page: str) -> str:
    return (WEB / page).read_text(encoding="utf-8")


def _header(page: str) -> str:
    html = _html(page)
    m = re.search(r"<header\b.*?</header>", html, re.S)
    assert m, f"{page}: нет <header>"
    return m.group(0)


def _mark(page: str) -> str:
    m = MARK_RE.search(_header(page))
    assert m, f"{page}: в шапке нет метки «Жол» (.brand-mark)"
    return m.group(1)


def test_same_brand_mark_on_all_pages():
    marks = {page: _mark(page) for page in PAGES}
    reference = marks["index.html"]
    assert 'viewBox="0 0 24 24"' in reference and 'stroke="#2f5bff"' in reference
    for page, mark in marks.items():
        assert mark == reference, f"{page}: метка «Жол» отличается от главной"


@pytest.mark.parametrize("page", PAGES)
def test_brand_name_next_to_mark(page):
    assert re.search(r'<(?:span|div) class="brand-name">Жол</(?:span|div)>', _header(page)), page


@pytest.mark.parametrize("page", [p for p in PAGES if p != "index.html"])
def test_brand_links_home(page):
    """Метка «Жол» на внутренних страницах — ссылка на главную «/»."""
    assert re.search(r'<a class="brand" href="/"', _header(page)), page


@pytest.mark.parametrize("page", PAGES)
def test_links_to_neighbour_sections(page):
    hrefs = set(re.findall(r'<a\b[^>]*\shref="([^"]+)"', _header(page)))
    for href in LINKS[page]:
        assert href in hrefs, f"{page}: в шапке нет ссылки на {href}"


@pytest.mark.parametrize("page", PAGES)
def test_language_switch(page):
    header = _header(page)
    m = re.search(r'<div class="[^"]*\b(?:lang|lang-switch)\b[^"]*" role="group"[^>]*>(.*?)</div>', header, re.S)
    assert m, f"{page}: нет переключателя языка"
    assert re.search(r'<button type="button" data-lang="ru"[^>]*>Рус</button>', m.group(1)), page
    assert re.search(r'<button type="button" data-lang="kk"[^>]*>Қаз</button>', m.group(1)), page


@pytest.mark.parametrize("page", PAGES)
def test_theme_button_with_both_icons(page):
    header = _header(page)
    m = re.search(r'<button type="button" class="theme-btn" id="themeBtn".*?</button>', header, re.S)
    assert m, f"{page}: нет кнопки темы"
    assert 'class="i-moon"' in m.group(0) and 'class="i-sun"' in m.group(0), page


@pytest.mark.parametrize("page", [p for p in PAGES if p != "index.html"])
def test_theme_script_and_shared_shell(page):
    """Внутренние страницы: кнопку темы ведёт web/theme.js, размеры шапки — общий web/shell.css."""
    html = _html(page)
    assert '<script src="/web/theme.js"></script>' in html, page
    assert '<link rel="stylesheet" href="/web/shell.css">' in html, page
    assert '<header class="topbar">' in html, page


@pytest.mark.parametrize("page", PAGES)
def test_colour_variables_from_shared_sheets(page):
    """Цвета — из web/style.css (главная, «Вопрос классу») или web/teacher.css (кабинет, тренажёр, готовность)."""
    html = _html(page)
    assert ('href="/web/style.css"' in html) or ('href="/web/teacher.css"' in html), page


def test_teacher_palette_matches_main_palette():
    """Светлая тема: основные цвета кабинета (teacher.css) — те же, что на главной (style.css)."""
    def light(name: str) -> dict[str, str]:
        css = (WEB / name).read_text(encoding="utf-8")
        block = css[css.index(":root {"):]
        block = block[: block.index("}")]
        return {k: v.strip().lower() for k, v in re.findall(r"--([\w-]+):\s*([^;]+);", block)}

    main, teacher = light("style.css"), light("teacher.css")
    pairs = {"desk": "bg", "paper": "card", "ink": "text", "muted": "muted", "line": "line",
             "line-strong": "line-strong", "pen": "accent", "pen-text": "accent-text",
             "pen-tint": "accent-soft", "ok": "ok", "warn": "warn", "header": "header"}
    for m_key, t_key in pairs.items():
        assert main[m_key] == teacher[t_key], (m_key, main[m_key], t_key, teacher[t_key])


@pytest.mark.parametrize("name", PAGES + ["practice.css", "poll.css", "ready.css"])
def test_no_external_urls(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert not re.search(r"https?://|//cdn|@import|fonts\.g", text), name

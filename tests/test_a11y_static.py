"""Доступность страниц «Жол» без браузера: язык документа, имена полей и кнопок, alt у картинок,
модальные листы, меньше движения (prefers-reduced-motion) и кольцо фокуса в прокручиваемой навигации."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PAGES = ["index.html", "practice.html", "teacher.html", "ready.html"]
# страница -> скрипт, который меняет язык документа при переключении ru/kk
LANG_JS = {"index.html": "app.js", "practice.html": "practice.js", "teacher.html": "teacher.js", "ready.html": "ready.js"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Tree(HTMLParser):
    """Плоский разбор: элементы с атрибутами, текстом внутри и стеком предков."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[dict] = []
        self.items: list[dict] = []

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": {k: (v or "") for k, v in attrs}, "text": "", "parents": [p["tag"] for p in self.stack],
                "children": []}
        if self.stack:
            self.stack[-1]["children"].append(node)
        self.items.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        for node in self.stack:
            node["text"] += data


def _parse(name: str) -> _Tree:
    t = _Tree()
    t.feed((WEB / name).read_text(encoding="utf-8"))
    return t


def _labels_for(tree: _Tree) -> set[str]:
    return {n["attrs"].get("for", "") for n in tree.items if n["tag"] == "label"}


@pytest.mark.parametrize("page", PAGES)
def test_html_has_lang(page):
    tree = _parse(page)
    html = next(n for n in tree.items if n["tag"] == "html")
    assert html["attrs"].get("lang") in {"ru", "kk"}, page


@pytest.mark.parametrize("page", PAGES)
def test_lang_attribute_follows_ui_language(page):
    js = (WEB / LANG_JS[page]).read_text(encoding="utf-8")
    assert re.search(r"(documentElement|root)\.lang\s*=", js), f"{LANG_JS[page]} не меняет <html lang>"


@pytest.mark.parametrize("page", PAGES)
def test_form_fields_have_names(page):
    tree = _parse(page)
    labelled = _labels_for(tree)
    bad = []
    for n in tree.items:
        if n["tag"] not in {"input", "select", "textarea"}:
            continue
        a = n["attrs"]
        if a.get("type") == "hidden" or "hidden" in a:
            continue
        named = (a.get("aria-label", "").strip() or a.get("aria-labelledby", "").strip() or a.get("title", "").strip()
                 or (a.get("id") and a["id"] in labelled) or "label" in n["parents"])
        if not named:
            bad.append(a.get("id") or a.get("name") or n["tag"])
    assert not bad, f"{page}: поля без доступного имени: {bad}"


@pytest.mark.parametrize("page", PAGES)
def test_icon_buttons_have_aria_label(page):
    """Кнопка-иконка (svg/img без текста) — с aria-label уже в разметке, до работы скриптов."""
    tree = _parse(page)

    def has_icon(n):
        return any(c["tag"] in {"svg", "img"} or has_icon(c) for c in n["children"])

    bad = []
    for n in tree.items:
        a = n["attrs"]
        if n["tag"] != "button" or n["text"].strip() or not has_icon(n):
            continue
        if not (a.get("aria-label", "").strip() or a.get("aria-labelledby", "").strip()):
            bad.append(a.get("id") or a.get("class") or "button")
    assert not bad, f"{page}: кнопки без имени: {bad}"


@pytest.mark.parametrize("page", PAGES)
def test_images_have_alt(page):
    tree = _parse(page)
    bad = [n["attrs"].get("src", "img") for n in tree.items if n["tag"] == "img" and "alt" not in n["attrs"]]
    assert not bad, f"{page}: img без alt: {bad}"


@pytest.mark.parametrize("page", PAGES)
def test_dialogs_are_named_and_modal(page):
    tree = _parse(page)
    for n in tree.items:
        a = n["attrs"]
        if n["tag"] == "dialog" or a.get("role") == "dialog":
            assert a.get("aria-labelledby") or a.get("aria-label"), f"{page}: диалог без имени: {a.get('id')}"
            if n["tag"] != "dialog":
                assert a.get("aria-modal") == "true", f"{page}: role=dialog без aria-modal: {a.get('id')}"


def test_plan_sheet_closes_on_escape_and_keeps_tab_inside():
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    assert re.search(r"e\.key === 'Escape' && !\$\('plan'\)\.hidden\) closePlan\(\)", js)
    assert re.search(r"e\.key === 'Tab' && !\$\('plan'\)\.hidden", js), "план: Tab должен ходить по кругу внутри"
    assert "planFrom.focus()" in js, "после закрытия плана фокус возвращается на кнопку"


def _sheets(page: str) -> list[str]:
    html = (WEB / page).read_text(encoding="utf-8")
    return re.findall(r'<link rel="stylesheet" href="/web/([\w.-]+\.css)"', html)


def _reduce_blocks(css: str) -> list[str]:
    out = []
    for m in re.finditer(r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{", css):
        depth, i = 1, m.end()
        while depth and i < len(css):
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i])
    return out


@pytest.mark.parametrize("page", PAGES)
def test_reduced_motion_switches_off_animation(page):
    """Каждая страница подключает лист, где при reduce у всех элементов нет анимаций и переходов."""
    ok = []
    for sheet in _sheets(page):
        for block in _reduce_blocks((WEB / sheet).read_text(encoding="utf-8")):
            if re.search(r"\*\s*,", block) and "animation: none !important" in block and "transition: none !important" in block:
                ok.append(sheet)
    assert ok, f"{page}: нет общего правила @media (prefers-reduced-motion: reduce)"


def test_infinite_animations_are_gated():
    """Бесконечные анимации (облако, скелетоны, пульс) — только внутри prefers-reduced-motion: no-preference
    или со страховкой reduce в том же наборе листов."""
    for sheet in sorted(WEB.glob("*.css")):
        if sheet.name.startswith("live"):
            continue
        css = sheet.read_text(encoding="utf-8")
        if re.search(r"animation:[^;]*infinite", css):
            assert "prefers-reduced-motion" in css, f"{sheet.name}: бесконечная анимация без prefers-reduced-motion"


def test_nav_focus_ring_is_drawn_inside_scrolling_nav():
    """.nav прокручивается по горизонтали и обрезает внешнее кольцо: у ссылок в ней кольцо внутри."""
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    m = re.search(r"\.nav a:focus-visible,\s*\.back-link:focus-visible,\s*\.site-link:focus-visible\s*\{([^}]*)\}", css)
    assert m and re.search(r"outline-offset:\s*-\d", m.group(1))


def test_skip_link_has_aa_contrast_in_both_themes():
    """Ссылка «К содержанию»: белый текст на --cta (#2f5bff, 5,2:1), а не на --accent тёмной темы (4,4:1)."""
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    m = re.search(r"\n\.skip \{([^}]*)\}", css)
    assert m and "background: var(--cta)" in m.group(1)
    assert re.findall(r"--cta:\s*(#[0-9a-fA-F]{6})", css)[:3] == ["#2f5bff"] * 3

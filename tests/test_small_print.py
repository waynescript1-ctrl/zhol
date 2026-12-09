"""Мелкие подписи сайта без браузера: размер шрифта не меньше 12 px на любой ширине,
а не только внутри правила для телефона (web/shell.css, @media max-width: 800px)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ROOT_PX = 18  # html { font-size } в web/style.css: .6rem = 10,8 px


def _css(name: str) -> str:
    return re.sub(r"/\*.*?\*/", "", (WEB / name).read_text(encoding="utf-8"), flags=re.S)


def _top_level_rules(css: str):
    """Правила вне @media: (селектор, тело). Вложенные блоки пропускаются целиком."""
    i, depth, start, out = 0, 0, 0, []
    while i < len(css):
        c = css[i]
        if c == "{":
            if depth == 0:
                sel, body_start = css[start:i].strip(), i + 1
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                if not sel.startswith("@"):
                    out.append((sel, css[body_start:i]))
                start = i + 1
        i += 1
    return out


def _px(value: str, parent_px: float = 16.0) -> float:
    value = value.strip()
    m = re.fullmatch(r"max\((.+),(.+)\)", value)
    if m:
        return max(_px(m.group(1), parent_px), _px(m.group(2), parent_px))
    m = re.fullmatch(r"([\d.]+)(px|rem|em)", value)
    assert m, value
    n, unit = float(m.group(1)), m.group(2)
    return n if unit == "px" else n * (ROOT_PX if unit == "rem" else parent_px)


def _last_font_size(name: str, selector: str) -> str:
    """Последнее значение font-size у селектора вне @media (каскад: последнее правило побеждает)."""
    found = None
    for sel, body in _top_level_rules(_css(name)):
        if selector in [s.strip() for s in sel.split(",")]:
            m = re.search(r"font-size:\s*([^;]+);", body)
            if m:
                found = m.group(1).strip()
    assert found, (name, selector)
    return found


@pytest.mark.parametrize("name,selector,parent_px", [
    ("flow.css", ".stamp", 16),            # штамп «< 0,1 с · офлайн»
    ("style.css", ".lesson-btn .count", 16),  # счётчик на «Итог занятия»
    ("errmap.css", ".em-subj", 13),        # предмет в карте ошибок
    ("teacher.css", ".err-n", 16),         # «#1», «#2» в частых ошибках
    ("teacher.css", ".donut .small", 16),  # «верно» в кольце (SVG 180×180 без масштаба)
])
def test_small_labels_are_at_least_12px_on_every_width(name, selector, parent_px):
    assert _px(_last_font_size(name, selector), parent_px) >= 12


def test_confidence_labels_wrap_instead_of_ellipsis():
    """Кнопки уверенности (web/confid.css): подпись не обрезается многоточием, в проекторе — уже поля."""
    css = _css("confid.css")
    rules = dict((sel, body) for sel, body in _top_level_rules(css))
    body = rules[".conf-seg button"]
    assert "ellipsis" not in body and "nowrap" not in body
    assert "white-space: normal" in body
    assert ":root.projector .conf-seg button" in rules

"""Цели нажатия на широком экране без браузера: кнопки уверенности, «Случайная задача» и Рус/Қаз
не ниже 32 px, а невидимая зона ::after добирает до 44 px. Вид при этом не меняется."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def _media_blocks(name: str, query: str) -> str:
    """Склеенное содержимое всех блоков @media с заданным условием."""
    css = re.sub(r"/\*.*?\*/", "", (WEB / name).read_text(encoding="utf-8"), flags=re.S)
    out = []
    for m in re.finditer(r"@media\s*([^{]+)\{", css):
        if query not in m.group(1):
            continue
        i, depth = m.end(), 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i - 1])
    assert out, (name, query)
    return "\n".join(out)


def _rule(block: str, selector: str) -> str:
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", block)
    assert m, selector
    return m.group(1)


def _hit_px(body: str) -> tuple[int, int]:
    """inset: -A 0 [-B] → (A, B) в px."""
    m = re.search(r"inset:\s*(-?\d+)px\s+0(?:\s+(-?\d+)px)?", body)
    assert m, body
    top = -int(m.group(1))
    bottom = -int(m.group(2)) if m.group(2) else top
    return top, bottom


def _min_height(body: str) -> int:
    return int(re.search(r"min-height:\s*(\d+)px", body).group(1))


def test_confidence_buttons_on_desktop():
    block = _media_blocks("confid.css", "min-width: 800px")
    btn = _rule(block, ".conf-seg button")
    assert _min_height(btn) >= 32 and "position: relative" in btn
    top, bottom = _hit_px(_rule(block, ".conf-seg button::after"))
    # inset ::after считается от внутреннего края рамки (1 px сверху и снизу)
    assert _min_height(btn) - 2 + top + bottom >= 44
    # снизу зона не доходит до «Подставить пример ошибки» (10 px под кнопкой)
    assert bottom - 1 < 10


def test_random_task_link_on_desktop():
    block = _media_blocks("flow.css", "min-width: 801px")
    btn = _rule(block, ".random-btn")
    assert _min_height(btn) >= 32 and "position: relative" in btn
    top, bottom = _hit_px(_rule(block, ".random-btn::after"))
    assert _min_height(btn) + top + bottom >= 44


def test_language_switch_on_desktop():
    block = _media_blocks("shell.css", "min-width: 801px")
    btn = _rule(block, ".top .lang-switch button, .topbar .lang button")
    assert _min_height(btn) >= 32 and "position: relative" in btn
    top, bottom = _hit_px(_rule(block, ".top .lang-switch button::after, .topbar .lang button::after"))
    assert _min_height(btn) + top + bottom >= 44

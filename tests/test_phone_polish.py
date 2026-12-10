"""Мелочи на телефоне и на 1366: знакомство, шапка главной, тур, кабинет, уверенность во время разбора.

Статическая часть — по коду web/. Браузерная (Playwright, если установлен; иначе пропуск) — на rule-бэкенде:
360×740, 390×844 и 1366×768, ru и kk."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.test_run_reach import base_url, browser  # noqa: F401  (фикстуры)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
STYLE = (WEB / "style.css").read_text(encoding="utf-8")
PHRASES = (WEB / "phrases.js").read_text(encoding="utf-8")

PHONES = [(360, 740), (390, 844)]


def _media(css: str, query: str) -> str:
    """Тела всех блоков @media с этим условием, склеенные."""
    out = []
    for m in re.finditer(r"@media\s*" + re.escape(query) + r"\s*\{", css):
        i, depth = m.end(), 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i - 1])
    return "\n".join(out)


def _page(browser, base_url, w, h, lang, theme="light"):  # noqa: F811
    mob = w < 800
    ctx = browser.new_context(viewport={"width": w, "height": h}, has_touch=mob, is_mobile=mob, color_scheme=theme)
    ctx.add_init_script(f"localStorage.setItem('tutor.ui', JSON.stringify('{lang}'))")
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    return ctx, pg, errors


def _settle(pg):
    """Окно знакомства появляется с лёгким масштабом (0,98 → 1): размеры меряем после анимаций."""
    pg.wait_for_function("() => !document.getAnimations().some((a) => a.playState === 'running')")


# ------------------------------------------------------------ знакомство: карточки «Как с тобой говорить?»

# слова, разорванные переносом посередине: у одного слова больше одной строки
BROKEN_WORDS = """() => [...document.querySelectorAll('.tone-pick label > span')].flatMap((card) => {
  const out = [], range = document.createRange(), tw = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = tw.nextNode())) {
    const re = /\\S+/g; let m;
    while ((m = re.exec(node.textContent))) {
      range.setStart(node, m.index); range.setEnd(node, m.index + m[0].length);
      if ([...range.getClientRects()].filter((r) => r.width > 0).length > 1) out.push(m[0]);
    }
  }
  return out;
})"""


def test_tone_cards_static():
    # неразрывный дефис U+2011 в «по‑дружески» держал слово целиком и рвал его посередине
    assert "‑" not in PHRASES
    assert 'toneDos: "по-дружески, тепло"' in PHRASES
    narrow = _media(STYLE, "(max-width: 400px)")
    assert re.search(r"\.tone-pick\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\)", narrow)
    assert re.search(r"\.tone-pick label > span\s*\{[^}]*flex-direction:\s*row[^}]*min-height:\s*44px", narrow)


@pytest.mark.parametrize("w,h", PHONES)
@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_tone_cards_phone(base_url, browser, w, h, lang):  # noqa: F811
    ctx, pg, errors = _page(browser, base_url, w, h, lang)
    pg.goto(base_url + "/")
    pg.wait_for_selector("#onboarding[open]")
    _settle(pg)
    cards = pg.evaluate("() => [...document.querySelectorAll('.tone-pick label')].map((l) => {"
                        " const r = l.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.height)]; })")
    assert len(cards) == 3
    assert len({x for x, _ in cards}) == 1, cards  # одна колонка
    assert all(hh >= 44 for _, hh in cards), cards
    assert pg.evaluate(BROKEN_WORDS) == []
    ctx.close()
    assert not errors, errors

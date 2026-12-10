"""Pitch slides (docs/pitch/slides.html): offline, stable order, number markers intact,
readable on 16:9 and 4:3 screens."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SLIDES = ROOT / "docs" / "pitch" / "slides.html"
HTML = SLIDES.read_text(encoding="utf-8")


def test_no_external_resources():
    # no CDN, web fonts or remote images: the deck opens from file:// without network
    assert not re.search(r"""(src|href)\s*=\s*["']https?://""", HTML)
    assert "@import" not in HTML
    assert not re.search(r"url\(\s*['\"]?https?://", HTML)
    for m in re.finditer(r"https?://[^\s\"'<]+", HTML):
        assert m.group(0).startswith("http://localhost:8000/"), m.group(0)


def test_slide_order_matches_script():
    titles = re.findall(r'<section class="slide[^"]*"(?: id="[^"]+")? data-title="([^"]+)"', HTML)
    assert titles == ["Проблема", "Решение", "Живой показ", "Было / стало", "Что улучшали",
                      "Что мы добавили", "Команда"]


def test_number_markers_balanced():
    opens = re.findall(r"<!--n:([A-Za-z0-9_]+)-->", HTML)
    assert opens and HTML.count("<!--/n-->") == len(opens)


def test_empty_markers_render_as_dash():
    # on stage an unfilled [ЦИФРА: …] is drawn as a quiet dash; ?chk=1 shows markers as is
    assert re.search(r"html:not\(\.show-marks\) mark\.tbd::after\s*\{[^}]*content:\s*\"—\"", HTML)
    assert 'classList.add("show-marks")' in HTML


def _browser():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright
    return sync_playwright


@pytest.mark.parametrize("w,h", [(1280, 720), (1366, 768), (1920, 1080), (1024, 768)])
@pytest.mark.parametrize("variant", ["", "?s4=metrics"])
def test_slides_fit_and_readable(w, h, variant):
    sync_playwright = _browser()
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # Playwright browser is not installed
            pytest.skip(f"chromium: {e}")
        ctx = br.new_context(viewport={"width": w, "height": h}, offline=True)
        pg = ctx.new_page()
        errors, remote = [], []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("request", lambda r: remote.append(r.url)
              if not r.url.startswith(("file:", "data:")) else None)
        pg.goto(SLIDES.as_uri() + variant)
        pg.keyboard.press("Home")
        for i in range(6):
            if i:
                pg.keyboard.press("ArrowRight")
            assert pg.evaluate("location.hash") == f"#{i + 1}"
            res = pg.evaluate(r"""() => {
              const st = document.getElementById('stage');
              const k = st.getBoundingClientRect().width / st.offsetWidth;
              const sl = document.querySelector('.slide.on'), sr = sl.getBoundingClientRect();
              const out = [], small = [], marks = [];
              const tw = document.createTreeWalker(sl, NodeFilter.SHOW_TEXT); let n;
              while ((n = tw.nextNode())) {
                if (!n.textContent.trim() || n.parentElement.closest('[aria-hidden=true]')) continue;
                const r = document.createRange(); r.selectNodeContents(n);
                const b = r.getBoundingClientRect(); if (!b.width) continue;
                const t = n.textContent.trim().slice(0, 30);
                if (b.right > sr.right + 1 || b.bottom > sr.bottom + 1 || b.left < sr.left - 1) out.push(t);
                if (parseFloat(getComputedStyle(n.parentElement).fontSize) * k < 18) small.push(t);
                if (/\[(ЦИФРА|ПРОВЕРИТЬ)/.test(n.textContent)) marks.push(t);
              }
              return {out, small, marks};
            }""")
            assert not res["out"], (i + 1, res["out"])
            assert not res["small"], (i + 1, res["small"])
            assert not res["marks"], (i + 1, res["marks"])
        pg.keyboard.press("ArrowLeft")
        assert pg.evaluate("location.hash") == "#5"
        pg.keyboard.press("2")
        assert pg.evaluate("location.hash") == "#2"
        ctx.close()
        br.close()
    assert not errors
    assert not remote


@pytest.mark.parametrize("w,h", [(390, 844), (360, 740)])
def test_slides_on_phone_read_as_one_column(w, h):
    # portrait phone: no stage scaling, all slides in one scrolling column, text >= 12 px, no overflow
    sync_playwright = _browser()
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # Playwright browser is not installed
            pytest.skip(f"chromium: {e}")
        ctx = br.new_context(viewport={"width": w, "height": h}, offline=True)
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.goto(SLIDES.as_uri())
        res = pg.evaluate(r"""() => {
          const small = [], out = [];
          for (const sl of document.querySelectorAll('.slide')) {
            const tw = document.createTreeWalker(sl, NodeFilter.SHOW_TEXT); let n;
            while ((n = tw.nextNode())) {
              if (!n.textContent.trim() || n.parentElement.closest('[aria-hidden=true]')) continue;
              const r = document.createRange(); r.selectNodeContents(n);
              const b = r.getBoundingClientRect(); if (!b.width) continue;
              const t = n.textContent.trim().slice(0, 30);
              if (parseFloat(getComputedStyle(n.parentElement).fontSize) < 12) small.push(t);
              if (b.right > innerWidth + 1 || b.left < -1) out.push(t);
            }
          }
          const shown = [...document.querySelectorAll('.slide')].filter(s => s.offsetHeight > 0).length;
          return {small, out, shown, phone: document.documentElement.classList.contains('phone'),
                  hscroll: document.documentElement.scrollWidth > innerWidth};
        }""")
        assert res["phone"] and res["shown"] == 6, res
        assert not res["small"], res["small"]
        assert not res["out"], res["out"]
        assert not res["hscroll"]
        pg.keyboard.press("5")
        assert pg.evaluate("location.hash") == "#5"
        assert pg.evaluate("scrollY") > 0
        ctx.close()
        br.close()
    assert not errors

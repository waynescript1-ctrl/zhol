"""Заставки: синее живое облако на баннерах главной, тренажёра и кабинета; дуги пути нет нигде."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def test_no_arc_anywhere():
    for f in list(WEB.glob("*.css")) + list(WEB.glob("*.html")) + [ROOT / "docs/pitch/slides.html"]:
        text = f.read_text(encoding="utf-8")
        assert "--arc-curve" not in text and "--arc-node" not in text, f.name
        assert 'class="arc"' not in text, f.name


def test_glow_on_every_hero_page():
    for page in ("index.html", "practice.html", "teacher.html"):
        html = (WEB / page).read_text(encoding="utf-8")
        assert "/web/glow.css" in html and "/web/glow.js" in html, page


def test_light_theme_glow_is_visible():
    js = (WEB / "glow.js").read_text(encoding="utf-8")
    assert "(dark ? 1.05 : 0.8)" in js

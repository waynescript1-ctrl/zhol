"""Заставки (главная, тренажёр, кабинет): живое облако и дуга пути с узлами — на всех трёх."""
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
GLOW = (WEB / "glow.css").read_text(encoding="utf-8")


def test_arc_drawn_above_glow_on_every_hero():
    assert ".hero::after, .page-hero::after {" in GLOW
    block = GLOW.split(".hero::after, .page-hero::after {", 1)[1].split("}", 1)[0]
    assert "var(--arc-curve)" in block and "var(--arc-node)" in block
    assert "z-index: 0" in block and "pointer-events: none" in block


def test_every_hero_page_loads_glow():
    for page in ("index.html", "practice.html", "teacher.html"):
        html = (WEB / page).read_text(encoding="utf-8")
        assert '/web/glow.css' in html and '/web/glow.js' in html, page

"""«Читать вслух»: линейный SVG-значок вместо эмодзи; при чтении — значок «стоп»."""
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"


def test_no_speaker_emoji():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert "🔊" not in js
    assert "function speakIcon()" in js and "speakIcon(), el(\"span\", { class: \"speak-label\" })" in js


def test_icon_styles_follow_pressed_state():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    assert ".speak-icon .i-stop { display: none; }" in css
    assert '.speak-btn[aria-pressed="true"] .speak-icon .i-play { display: none; }' in css
    assert '.speak-btn[aria-pressed="true"] .speak-icon .i-stop { display: inline; }' in css
    assert "stroke: currentColor" in css.split(".speak-icon {", 1)[1].split("}", 1)[0]

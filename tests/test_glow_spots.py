"""Синее пятно на всех заставках: живое облако на последнем слайде, мягкое пятно на окне приветствия,
«Вопрос классу», «Готовность к показу», «Итог занятия»; облако проявляется плавно."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


def test_onboarding_gets_soft_spot_not_second_cloud():
    # второе живое облако на главной удвоило бы работу видеокарты (test_glow_perf) — у окна неподвижное пятно
    assert "#onboarding { background-image: var(--spot);" in read("web/style.css")
    assert "onboarding" not in read("web/glow.js")


def test_cloud_fades_in_after_first_frame():
    js, css = read("web/glow.js"), read("web/glow.css")
    assert 'setAttribute("data-shown", "1")' in js
    assert ".glow-canvas[data-shown] { opacity: 1; }" in css
    assert "prefers-reduced-motion: reduce) { .glow-canvas { transition: none; }" in css


def test_soft_spot_on_screens_without_cloud():
    assert "--spot:" in read("web/style.css") and "--spot-c:" in read("web/style.css")
    assert "--spot:" in read("web/teacher.css")
    assert "#editView { background-image: var(--spot);" in read("web/poll.css")
    assert ".ready-head { background-image: var(--spot);" in read("web/ready.css")
    assert ".lesson-head { background: var(--spot-c) no-repeat; }" in read("web/style.css")


def test_first_and_last_slide_have_cloud():
    html = read("docs/pitch/slides.html")
    assert html.count('class="slide title cover"') == 2
    assert 'querySelectorAll(".slide.cover")' in html

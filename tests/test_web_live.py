"""Страница живого разбора web/live.html: отдаётся сервером, работает офлайн (без внешних адресов)."""

from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
FILES = ["live.html", "live.js", "live.css"]
CR, LF = chr(13), chr(10)
# любой http(s)-адрес, кроме локального сервиса, и протокол-относительные «//host/…» в src/href/url()
EXTERNAL = re.compile(r"https?://(?!localhost[:/]|127\.0\.0\.1[:/])|(?:src|href)=[\"']//|url\(\s*[\"']?//", re.I)


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("name", FILES)
def test_live_files_served(client, name):
    r = client.get(f"/web/{name}")
    assert r.status_code == 200
    assert r.text.replace(CR + LF, LF) == (WEB / name).read_text(encoding="utf-8")


def test_live_page_links_own_assets():
    html = (WEB / "live.html").read_text(encoding="utf-8")
    assert 'src="live.js"' in html and 'href="live.css"' in html


@pytest.mark.parametrize("name", FILES)
def test_live_no_external_urls(name):
    text = (WEB / name).read_text(encoding="utf-8")
    found = EXTERNAL.search(text)
    assert not found, found.group(0)
    assert "@import" not in text and "@font-face" not in text


def test_live_examples_not_from_open_data():
    """Примеры живого разбора хранит сервер (app/server.py); это свои демо-задачи, их нет
    ни в data/check.csv, ни в data/train.csv."""
    from app.server import LIVE_EXAMPLES
    assert 3 <= len(LIVE_EXAMPLES) <= 6 and {r["language"] for r in LIVE_EXAMPLES} == {"ru", "kk"}
    norm = lambda s: " ".join(s.split()).lower()  # noqa: E731
    for name in ("check.csv", "train.csv"):
        with open(ROOT / "data" / name, encoding="utf-8") as f:
            tasks = {norm(r["task"]) for r in csv.DictReader(f)}
        for ex in LIVE_EXAMPLES:
            assert norm(ex["task"]) not in tasks, (name, ex["id"])
            assert ex["correct_answer"] != ex["student_answer"], ex["id"]


def test_tutor_answers_live_request(client):
    r = client.post("/tutor", json={
        "subject": "math", "language": "kk", "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?",
        "correct_answer": "13", "student_answer": "11"})
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data["diagnosis"], str) and isinstance(data["check_question"], str)
    assert isinstance(data["hint_steps"], list)


def _ui_dicts():
    """Словарь T из live.js: строки и ключи ru и kk (простой разбор, без исполнения JS)."""
    js = (WEB / "live.js").read_text(encoding="utf-8")
    body = js[js.index("var T = {"):js.index("function storedUi")]
    ru, kk = body.split("\n    kk: {", 1)

    def pairs(part):
        return dict(re.findall(r'(\w+): "((?:[^"\\]|\\.)*)"', part))

    def keys(part):
        return set(re.findall(r"(?:^\s*|[{,]\s*)(\w+):", part, re.M)) - {"ru", "kk"}

    return pairs(ru), pairs(kk), keys(ru), keys(kk)


def test_live_ui_has_kk_and_ru_with_same_keys():
    ru, kk, ru_keys, kk_keys = _ui_dicts()
    assert ru_keys == kk_keys and len(ru_keys) > 25
    html = (WEB / "live.html").read_text(encoding="utf-8")
    for key in re.findall(r'data-t(?:-aria)?="(\w+)"', html):
        assert key in ru_keys, key
    # казахские фразы действительно казахские (термины вроде «JSON» и «физика» не в счёт)
    for key in ("note", "idleWide", "idleNarrow", "correct", "startHint", "student", "noServer", "request"):
        assert re.search("[әғқңөұүһі]", kk[key]), key
    assert 'data-lang="kk"' in html and 'data-lang="ru"' in html


def test_live_narrow_hint_does_not_say_left():
    ru, kk, _, _ = _ui_dicts()
    assert "слева" in ru["idleWide"] and "слева" not in ru["idleNarrow"]
    assert "сол жақ" in kk["idleWide"].lower() and "сол жақ" not in kk["idleNarrow"].lower()
    assert "max-width: 900px" in (WEB / "live.js").read_text(encoding="utf-8")


def test_live_touch_targets_and_min_text():
    css = (WEB / "live.css").read_text(encoding="utf-8")
    assert "button,select,input{min-height:44px}" in css
    assert ".note{font-size:max(13px" in css and ".mini{font-size:max(13px" in css

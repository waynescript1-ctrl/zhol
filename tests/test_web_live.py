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


def test_live_examples_match_check_csv():
    with open(ROOT / "data" / "check.csv", encoding="utf-8") as f:
        rows = {r["id"]: r for r in csv.DictReader(f)}
    js = (WEB / "live.js").read_text(encoding="utf-8")
    ids = re.findall(r'\{id: (\d+), subject: "(\w+)", language: "(\w+)"', js)
    assert 4 <= len(ids) <= 6 and {lang for _, _, lang in ids} == {"ru", "kk"}
    for i, subject, lang in ids:
        row = rows[i]
        assert (row["subject"], row["language"]) == (subject, lang)
        for key in ("task", "correct_answer", "student_answer"):
            assert f'{key}: "{row[key]}"' in js, (i, key)


def test_tutor_answers_live_request(client):
    r = client.post("/tutor", json={
        "subject": "math", "language": "kk", "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?",
        "correct_answer": "13", "student_answer": "11"})
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data["diagnosis"], str) and isinstance(data["check_question"], str)
    assert isinstance(data["hint_steps"], list)

"""Страница «Вопрос классу» (web/poll.html): файлы на месте, ru/kk, без сети, без процентов."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
FILES = ["poll.html", "poll.js", "poll.css"]
BANNED = ["жюри", "хакатон", "конкурс", "баллы", "проверяющий", "ревью"]


def _dict(lang: str) -> dict[str, str]:
    js = (WEB / "poll.js").read_text(encoding="utf-8")
    start = js.index(f"    {lang}: {{\n")
    end = js.index("\n    }", start)
    return dict(re.findall(r"^\s{6}(\w+):\s*'((?:[^'\\]|\\.)*)'", js[start:end], re.M))


@pytest.mark.parametrize("name", FILES)
def test_file_exists(name):
    assert (WEB / name).is_file()


@pytest.mark.parametrize("name", FILES)
def test_no_external_urls(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert not re.search(r"https?://|//cdn|@import|fonts\.g", text), name


@pytest.mark.parametrize("name", FILES)
def test_no_banned_words(name):
    text = (WEB / name).read_text(encoding="utf-8").lower()
    for w in BANNED:
        assert w not in text, (name, w)


def test_ru_kk_keys_match():
    ru, kk = _dict("ru"), _dict("kk")
    assert len(ru) > 20
    assert set(ru) == set(kk), sorted(set(ru) ^ set(kk))
    assert all(v.strip() for v in list(ru.values()) + list(kk.values()))


def test_no_percentages():
    """Только количество рук: ни знака процента, ни слов «процент» / «пайыз» в странице и скрипте."""
    for name in ["poll.html", "poll.js"]:
        text = (WEB / name).read_text(encoding="utf-8")
        body = text.split("<body", 1)[-1] if name.endswith(".html") else text
        assert "%" not in body, name
        assert not re.search(r"процент|пайыз", body, re.I), name


def test_page_wiring():
    html = (WEB / "poll.html").read_text(encoding="utf-8")
    for src in ["/web/style.css", "/web/poll.css", "/web/theme.js", "/web/poll.js"]:
        assert src in html, src
    js = (WEB / "poll.js").read_text(encoding="utf-8")
    assert "'zhol.poll.v1'" in js and "'tutor.ui'" in js
    assert "fetch(" not in js and "XMLHttpRequest" not in js


def test_font_sizes_not_below_12px():
    css = (WEB / "poll.css").read_text(encoding="utf-8")
    for n in re.findall(r"font-size:\s*(\d+)px", css):
        assert int(n) >= 12, n

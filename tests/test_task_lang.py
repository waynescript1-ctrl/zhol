"""Разбор идёт на языке задачи: русская задача в kk-интерфейсе (и наоборот) размечена lang,
чтобы экранный диктор читал «Твой ответ», «Пропустить задачу», «Новый ответ» с верным произношением.

Статическая часть — по коду web/app.js и web/confid.js. Браузерная (Playwright, если установлен)
открывает русскую задачу в kk-интерфейсе и казахскую в ru-интерфейсе."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CONF = (ROOT / "web" / "confid.js").read_text(encoding="utf-8")


def _fn(src: str, head: str) -> str:
    body = src[src.index(head):]
    return body[: body.index("\n  }\n")]


def test_sheet_takes_task_language():
    assert "dialog.lang = x.language" in _fn(APP, "function openSheet(x)")


def test_welcome_falls_back_to_ui_language():
    assert 'dialog.removeAttribute("lang")' in _fn(APP, "function renderEmpty()")


def test_json_box_keeps_ui_language():
    assert 'el("details", { class: "json-box", lang: state.ui }' in _fn(APP, "function jsonBox()")


def test_confidence_question_has_lang():
    assert "root.lang = l" in CONF


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base_url():
    pytest.importorskip("playwright.sync_api")
    port = _free_port()
    env = dict(os.environ, TUTOR_BACKEND="rule")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.server:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        else:
            pytest.skip("сервер не поднялся")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


PROBE = """() => {
  const L = (e) => e && e.closest('[lang]') && e.closest('[lang]').lang;
  const one = (s) => document.querySelector('#dialog ' + s);
  return { label: L(one('.label')), skip: L(one('.tail .quiet-links .link')), input: L(one('form.retry input')),
           ask: L(one('.tail .conf-ask')), html: document.documentElement.lang };
}"""


@pytest.mark.parametrize("ui,sample,task_lang", [("kk", "56", "ru"), ("ru", "16", "kk")])
def test_sheet_labels_are_marked_with_task_language(base_url, ui, sample, task_lang):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # браузер Playwright не установлен
            pytest.skip(f"chromium: {e}")
        pg = br.new_page(viewport={"width": 1366, "height": 768})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base_url + "/")
        # в списке — только задачи на языке интерфейса: задачу выбираем на её языке,
        # а интерфейс переключаем посреди разбора (задача в работе остаётся на листе и в списке)
        pg.click(f"#onboarding [data-lang={task_lang}]")
        pg.fill("#obName", "Айгерим")
        pg.click("#obSubmit")
        if not pg.locator(f'#sampleSelect option[value="{sample}"]').count():
            br.close()
            pytest.skip(f"нет задачи {sample} в списке")
        pg.select_option("#sampleSelect", sample)
        pg.fill("#studentAnswer", "99999")
        pg.click("#runBtn")
        pg.locator(".tail.retry-entry input").wait_for(timeout=20000)
        pg.click(f'.top [data-lang="{ui}"]')
        pg.locator(".tail.retry-entry input").wait_for(timeout=20000)
        assert pg.evaluate("document.getElementById('sampleSelect').value") == sample
        got = pg.evaluate(PROBE)
        br.close()
    assert got == {"label": task_lang, "skip": task_lang, "input": task_lang, "ask": task_lang, "html": ui}
    assert not errors

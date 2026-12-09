"""«Насколько ты уверен?» (web/confid.js): поле попытки необязательное, старый журнал читается,
тексты есть на ru и kk, на сервер уверенность не уходит."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"
NODE = shutil.which("node")


def run_js(code: str):
    """phrases.js + confid.js в node с пустым window; code — выражение, результат — JSON."""
    if not NODE:
        pytest.skip("node не найден")
    src = (
        "const window = globalThis; globalThis.window = window;\n"
        + (WEB / "phrases.js").read_text(encoding="utf-8") + "\n"
        + (WEB / "confid.js").read_text(encoding="utf-8") + "\n"
        + f"process.stdout.write(JSON.stringify(({code})));\n"
    )
    out = subprocess.run([NODE, "-e", src], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_old_journal_answer_unchanged():
    # запись журнала без поля уверенности читается как раньше — ровно {t, ex}
    got = run_js('[{t: "35", ex: false}, {t: "70", ex: true}, {t: 5}].map(JolConf.cleanAnswer)')
    assert got == [{"t": "35", "ex": False}, {"t": "70", "ex": True}, {"t": "5", "ex": False}]


def test_confidence_field_optional_and_checked():
    got = run_js(
        '[{t: "35", ex: false, c: "sure", w: true}, {t: "1", ex: false, c: "maybe", w: true},'
        ' {t: "2", ex: true, c: "sure", w: true}, {t: "3", ex: false, c: "guess"}].map(JolConf.cleanAnswer)'
    )
    assert got[0] == {"t": "35", "ex": False, "c": "sure", "w": True}
    assert got[1] == {"t": "1", "ex": False}  # неизвестное значение отбрасывается
    assert got[2] == {"t": "2", "ex": True}  # пример ошибки — не ответ ученика, без уверенности
    assert got[3] == {"t": "3", "ex": False, "c": "guess"}


def test_answers_from_log_and_sure_wrong():
    log = [
        {"k": "ans", "text": "35", "conf": "sure"}, {"k": "res", "correct": False},
        {"k": "hint"},
        {"k": "ans", "text": "50"}, {"k": "res", "correct": False},
        {"k": "ans", "text": "70", "conf": "sure"}, {"k": "res", "correct": True},
        {"k": "ans", "text": "9", "conf": "guess"}, {"k": "res", "correct": False},
    ]
    got = run_js(f"(() => {{ const a = JolConf.answersFromLog({json.dumps(log)}); return [a, JolConf.sureWrong(a)]; }})()")
    answers, n = got
    assert answers == [
        {"t": "35", "ex": False, "c": "sure", "w": True},
        {"t": "50", "ex": False},
        {"t": "70", "ex": False, "c": "sure"},
        {"t": "9", "ex": False, "c": "guess", "w": True},
    ]
    assert n == 1
    # старый журнал без уверенности — ноль, строки в итоге нет
    assert run_js('JolConf.sureWrong([{t: "1", ex: false}, {t: "2", ex: false}])') == 0
    assert run_js("JolConf.sureWrong(undefined)") == 0


def test_phrases_ru_kk():
    got = run_js(
        '["ru", "kk"].map((l) => ({ ask: UI[l].confAsk, conf: UI[l].conf, wrong: UI[l].confWrong(2),'
        ' note: UI[l].confWrongNote, path: UI[l].pathConfWrong, cls: UI[l].classConfWrong }))'
    )
    for row in got:
        assert set(row["conf"]) == {"sure", "think", "guess"}
        assert all(isinstance(v, str) and v for v in row.values() if not isinstance(v, dict))
        assert "2" in row["wrong"] and "%" not in row["wrong"]
    ru, kk = got
    assert ru["conf"] == {"sure": "Точно знаю", "think": "Думаю", "guess": "Угадываю"}
    assert "сен" in kk["ask"].lower()  # ученику — на «сен»
    assert re.search(r"[әғқңөұүһі]", kk["note"].lower())


def test_confidence_not_sent_to_server():
    # формат запросов не меняется: уверенность живёт только в журнале браузера
    app = (WEB / "app.js").read_text(encoding="utf-8")
    practice = (WEB / "practice.js").read_text(encoding="utf-8")
    for body in re.findall(r'api\("/(?:demo/)?(?:tutor|check)"[^;]*;', app):
        assert "conf" not in body
    m = re.search(r"/answer',\s*\{[^}]*\}", practice)
    assert m and "conf" not in m.group(0) and "sure" not in m.group(0)


def test_pages_wire_widget():
    for page in ("index.html", "practice.html"):
        html = (WEB / page).read_text(encoding="utf-8")
        assert "/web/confid.js" in html and "/web/confid.css" in html
        assert html.index("/web/confid.js") < html.index("/web/app.js" if page == "index.html" else "/web/practice.js")
    sw = (WEB / "sw.js").read_text(encoding="utf-8")
    assert "'/web/confid.js'" in sw and "'/web/confid.css'" in sw
    js = (WEB / "confid.js").read_text(encoding="utf-8")
    assert 'role", "radiogroup"' in js and "aria-checked" in js and "ArrowRight" in js
    cls = (WEB / "class.js").read_text(encoding="utf-8")
    assert "JolConf.cleanAnswer" in cls and "JolConf.answersFromLog" in cls

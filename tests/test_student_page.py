"""Главная (ученик): тексты ru без рода, новые ключи ru+kk, режим по умолчанию, вкладки во время
разбора, маска ответа учителя, очистка журнала класса только через подтверждение."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"
NODE = shutil.which("node")


def phrases():
    if not NODE:
        pytest.skip("node не найден")
    src = (
        "const window = globalThis; globalThis.window = window;\n"
        + (WEB / "phrases.js").read_text(encoding="utf-8") + "\n"
        + "const f = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, typeof v === 'function' ? String(v) : v]));\n"
        + "process.stdout.write(JSON.stringify({UI: {ru: f(UI.ru), kk: f(UI.kk)}, TONE: {ru: Object.fromEntries(Object.entries(TONE.ru).filter(([k]) => k !== 'step').map(([k, v]) => [k, f(v)]))}}));\n"
    )
    out = subprocess.run([NODE, "-e", src], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_new_keys_ru_kk():
    p = phrases()["UI"]
    for k in ("switchAsk", "switchYes", "switchNo", "taskFoldLabel", "taskFoldEdit", "subjectNote", "classClearAsk"):
        assert p["ru"].get(k) and p["kk"].get(k), k
    assert "сохраните" in p["ru"]["classClearAsk"].lower()
    assert p["ru"]["backendNote"] == "Без модели: ответы по шаблонам"
    assert "backendRule" not in p["ru"] and "backendRule" not in p["kk"]


# мужской род в обращении к ученику: «получил», «понял», «уверен», «был», «сам», «готов»…
GENDERED = re.compile(r"\b(получил|понял|думал|изменил|закрепил|успел|был|сам|готов|уверен|записал)\b", re.I)


def test_ru_student_texts_without_gender():
    p = phrases()
    # строки «Итога класса» (class*) — для учителя и не про ученика
    texts = [v for k, v in p["UI"]["ru"].items() if isinstance(v, str) and not k.startswith("class")]
    for tone in p["TONE"]["ru"].values():
        texts += [v for v in tone.values() if isinstance(v, str)]
    texts += list(p["UI"]["ru"]["conf"].values())
    bad = [s for s in texts if GENDERED.search(s)]
    assert not bad, bad


def test_default_mode_explain_and_tabs_not_locked():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'store.get("tutor.mode", "explain")' in app
    # вкладки «Из списка / Задача учителя» во время разбора не заперты: спрашивают и переключают
    assert re.search(r'\["srcSample", "srcCustom"\]\.forEach\(\(id\) => \{ \$\(id\)\.disabled = state\.busy; \}\)', app)
    assert 'ask(t("switchAsk")' in app


def test_index_mask_subject_and_onboarding():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'class="secret-dots" aria-hidden="true">••••<' in html
    assert re.search(r'<select id="cSubject" required', html)
    cls = (WEB / "class.js").read_text(encoding="utf-8")
    assert "classOpenProfile" not in cls  # в знакомстве ученика ссылки на итог класса нет
    actions = re.search(r'class="lesson-actions class-actions">(.*?)</div>', cls, re.S).group(1)
    assert "classClear" not in actions  # очистка — не среди главных кнопок
    assert 'id="classClearDlg"' in cls and 'id="classClearSave"' in cls

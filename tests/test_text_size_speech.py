"""Главная ученика: размер текста (A− / A+) и «Читать вслух» у разбора репетитора.

Статические проверки: строки ru/kk, CSS-переменная --text-scale на :root, ключ localStorage
'zhol.textsize', кнопка «Читать вслух» появляется только при голосе для языка разбора,
верный ответ в озвучку не попадает. Поведение в браузере (нет голосов — нет кнопки,
крупный шрифт без переполнения на 360/390 px) проверялось Playwright вручную.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"
APP = (WEB / "app.js").read_text(encoding="utf-8")
CSS = (WEB / "style.css").read_text(encoding="utf-8")
HTML = (WEB / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")


def ui():
    if not NODE:
        pytest.skip("node не найден")
    src = (
        "const window = globalThis; globalThis.window = window;\n"
        + (WEB / "phrases.js").read_text(encoding="utf-8") + "\n"
        + "const k = ['textSize','textSizeDown','textSizeUp','textSizeNames','readAloud','readStop'];\n"
        + "const pick = (o) => Object.fromEntries(k.map((x) => [x, o[x]]));\n"
        + "process.stdout.write(JSON.stringify({ru: pick(UI.ru), kk: pick(UI.kk)}));\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        js = Path(tmp) / "ui.js"
        js.write_text(src, encoding="utf-8")
        out = subprocess.run([NODE, str(js)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_strings_ru_kk():
    d = ui()
    assert d["ru"]["readAloud"] == "Читать вслух"
    assert d["kk"]["readAloud"] == "Дауыстап оқу"
    for lang in ("ru", "kk"):
        for key in ("textSize", "textSizeDown", "textSizeUp", "readStop"):
            assert isinstance(d[lang][key], str) and d[lang][key].strip(), (lang, key)
        names = d[lang]["textSizeNames"]
        assert isinstance(names, list) and len(names) == 3 and all(n.strip() for n in names), lang
    assert d["ru"]["textSizeNames"] == ["Обычный", "Крупный", "Очень крупный"]
    # казахские строки — не копия русских
    assert d["kk"]["textSize"] != d["ru"]["textSize"]
    assert d["kk"]["textSizeNames"] != d["ru"]["textSizeNames"]


def test_css_variable_on_root():
    root = re.search(r":root\s*\{(.*?)\n\}", CSS, re.S).group(1)
    assert re.search(r"--text-scale:\s*1;", root)
    assert "font-size: calc(18px * var(--text-scale))" in root
    # все экранные базовые размеры (планшет, большой экран, телефон) масштабируются той же переменной
    for px in ("16px", "17px", "21px"):
        assert f":root {{ font-size: calc({px} * var(--text-scale)); }}" in CSS, px
    assert not re.search(r":root\s*\{\s*font-size:\s*\d+px;\s*\}", CSS), "базовый размер без --text-scale"


def test_three_steps_and_storage_key():
    assert 'const TEXT_SCALES = ["1", "1.15", "1.3"];' in APP
    assert 'const TEXT_SIZE_KEY = "zhol.textsize";' in APP
    assert 'root.style.setProperty("--text-scale"' in APP
    # выбор применяется ещё в <head>, до отрисовки (без вспышки мелкого текста)
    head = HTML.split("</head>")[0]
    assert 'localStorage.getItem("zhol.textsize")' in head
    assert '"--text-scale"' in head


def test_controls_in_profile_dialog():
    dlg = re.search(r'<dialog id="onboarding".*?</dialog>', HTML, re.S).group(0)
    for bid in ("textSizeDown", "textSizeUp", "textSizeName"):
        assert f'id="{bid}"' in dlg, bid
    assert "A−" in dlg and "A+" in dlg
    # внутри формы method=dialog: кнопки не должны отправлять форму
    for m in re.finditer(r'<button[^>]*id="textSize(?:Down|Up)"[^>]*>', dlg):
        assert 'type="button"' in m.group(0)
    assert 'data-i18n-aria="textSizeDown"' in dlg and 'data-i18n-aria="textSizeUp"' in dlg


def test_speak_button_only_with_voice_for_lang():
    # голос подбирается строго по языку разбора: ru → ru-*, kk → kk-*
    fn = re.search(r"function voiceFor\(lang\) \{.*?\n  \}", APP, re.S).group(0)
    assert "getVoices()" in fn
    assert 'vl.startsWith(want + "-")' in fn
    sync = re.search(r"function syncSpeak\(host\) \{.*?\n  \}", APP, re.S).group(0)
    assert "if (voiceFor(host.dataset.speakLang))" in sync
    assert "have.remove()" in sync          # голос пропал — кнопка убирается
    assert "voiceschanged" in APP           # голоса пришли позже — кнопка появляется
    # кнопка создаётся только через syncSpeak (а он — только при голосе)
    assert APP.count("speakButton(") == 2   # объявление + вызов в syncSpeak
    assert "speakButton(host.dataset.speakLang" in sync


def test_second_press_stops_and_no_correct_answer():
    sp = re.search(r"function speak\(b\) \{.*?\n  \}", APP, re.S).group(0)
    assert "if (speaking === b) { stopSpeech(); return; }" in sp
    assert "synth.cancel()" in APP
    # озвучка — только из разбора на листе: ни correct_answer, ни поля «верный ответ»
    block = APP[APP.index("«Читать вслух» у разбора"):APP.index("function openSheet(")]
    for bad in ("correct_answer", "cCorrect", "correctAnswer"):
        assert bad not in block, bad
    explain = re.search(r"function explainBlock\(.*?\n  \}", APP, re.S).group(0)
    assert "attachSpeak(diag, lang" in explain
    assert "correct_answer" not in explain


def test_speak_lang_is_task_lang():
    explain = re.search(r"function explainBlock\(.*?\n  \}", APP, re.S).group(0)
    assert "const lang = sheet.x.language" in explain
    assert 'u.lang = voice.lang' in APP

"""Видео: сценарий записи (docs/demo/record/record_demo.py) и титровые кадры (video/cards/index.html).

Без браузера и ffmpeg: проверяем, что селекторы записи есть в интерфейсе, а в кадрах нет чисел-заглушек.
"""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REC = ROOT / "docs" / "demo" / "record" / "record_demo.py"
CARDS = ROOT / "video" / "cards" / "index.html"
WEB = "\n".join((ROOT / "web" / n).read_text(encoding="utf-8")
                for n in ("index.html", "app.js", "think.js", "confid.js", "tour.js"))


def _rec():
    spec = importlib.util.spec_from_file_location("record_demo", REC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_record_defaults():
    a = _rec().parse_args([])
    assert a.think is False  # пауза «Подумай» в записи снята
    assert a.conf in ("sure", "think", "guess")
    assert 20 <= a.gif_len <= 25
    assert not re.search(r"\b(Забыл|Понял|Ошибся)\b", a.takeaway)  # «Мой вывод» без рода


def test_record_selectors_exist_in_ui():
    src = REC.read_text(encoding="utf-8")
    for token in ("sampleSelect", "studentAnswer", "runBtn", "lessonBtn", "lessonView", "onboarding",
                  "obName", "obSubmit", "obThink", "waiting", "retry-entry", "takeaway-entry",
                  "zt-cover", "zt-end", "zt-root"):
        assert token in src, token
        assert token in WEB, f"{token}: нет в web/"
    assert 'data-mode="socrates"' in src and "socrates" in WEB
    assert "data-conf" in src and "dataset.conf" in WEB  # кнопки уверенности: data-conf="sure|think|guess"
    assert "tutor.think" in WEB  # ключ настройки, который снимает галочка #obThink


def test_cards_no_placeholders_and_keys_known():
    html = CARDS.read_text(encoding="utf-8")
    body = html.split("<script>")[0]
    assert "[ЦИФРА]" not in body and "[ССЫЛКА]" not in body
    import json
    numbers = json.loads((ROOT / "docs" / "numbers.json").read_text(encoding="utf-8"))
    # *_base и quality_holdout_* необязательны: без значения блок с ними не показывается (data-need)
    optional = re.compile(r"_base$|^quality_holdout_")
    for key in re.findall(r'data-key="([^"]+)"', body):
        assert key in numbers or optional.search(key), key
    for keys in re.findall(r'data-need(?:-any)?="([^"]+)"', body):
        for key in keys.split():
            assert key in numbers or optional.search(key), key


def test_cards_ru_without_gender():
    body = CARDS.read_text(encoding="utf-8").split("<script>")[0]
    ru = re.sub(r'data-kk="[^"]*"', "", body)
    for word in ("Ошибся", "Забыл", "решил", "продифференцировал", "уверен?"):
        assert word not in ru, word

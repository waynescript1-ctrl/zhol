"""Кабинет учителя (web/teacher.*): страница отдаётся, работает офлайн, словарь ru/kk полный."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
FILES = sorted(WEB.glob("teacher.*"))


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def test_files_exist():
    names = {p.name for p in FILES}
    assert {"teacher.html", "teacher.js", "teacher.css", "teacher.demo.csv"} <= names


@pytest.mark.parametrize("name", ["teacher.html", "teacher.js", "teacher.css", "teacher.demo.csv"])
def test_served(client, name):
    r = client.get(f"/web/{name}")
    assert r.status_code == 200
    assert r.content == (WEB / name).read_bytes()


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_external_links(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"https?://", text, re.I), "внешняя ссылка: страница должна работать без сети"
    assert "//cdn" not in text and "@import" not in text


def dictionaries() -> dict[str, set[str]]:
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    body = js[js.index("const I18N = {"):js.index("const LANG_KEY")]
    out = {}
    for lang in ("ru", "kk"):
        m = re.search(r"\n    " + lang + r": \{\n(.*?)\n    \},", body, re.S)
        assert m, f"нет словаря {lang}"
        keys = re.findall(r"^      (\w+):", m.group(1), re.M)
        assert len(keys) == len(set(keys)), f"повтор ключа в {lang}"
        out[lang] = set(keys)
    return out


def test_dictionary_keys_match():
    d = dictionaries()
    assert d["ru"] and d["ru"] == d["kk"], d["ru"] ^ d["kk"]


def test_html_keys_in_dictionary():
    d = dictionaries()["ru"]
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    used = set(re.findall(r'data-i18n(?:-aria)?="(\w+)"', html))
    assert used and used <= d, used - d
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    called = set(re.findall(r"\bt\('(\w+)'", js))
    assert called <= d, called - d


def test_demo_rows_come_from_check_csv():
    """Пример класса не выдуман: каждая задача и ответ ученика — строка из data/check.csv,
    а верный ответ, который сервер подставляет по source=check и id, — ответ той же строки."""
    from app.classroom import DEMO_ANSWERS, DEMO_SOURCE

    src = {r["id"]: r for r in csv.DictReader(open(ROOT / "data" / "check.csv", encoding="utf-8"))}
    demo = list(csv.DictReader(io.StringIO((WEB / "teacher.demo.csv").read_text(encoding="utf-8"))))
    assert 12 <= len(demo) <= 15
    assert {r["language"] for r in demo} == {"ru", "kk"}
    for r in demo:
        s = src[r["id"]]
        for k in ("subject", "topic", "language", "task", "student_answer", "error_type"):
            assert r[k] == s[k]
        assert r["source"] == DEMO_SOURCE
        assert DEMO_ANSWERS[r["id"]] == s["correct_answer"]
        assert r["student"]
    assert set(DEMO_ANSWERS) == {r["id"] for r in demo}


def test_demo_csv_has_no_correct_answer():
    """Браузер не получает верных ответов примера класса: ни колонки, ни значения в неверных
    ответах учеников (верный ответ ученика — это его собственный ответ)."""
    from app.classroom import DEMO_ANSWERS

    text = (WEB / "teacher.demo.csv").read_text(encoding="utf-8")
    demo = list(csv.DictReader(io.StringIO(text)))
    assert "correct_answer" not in demo[0]
    src = {r["id"]: r for r in csv.DictReader(open(ROOT / "data" / "check.csv", encoding="utf-8"))}
    wrong = [r for r in demo if src[r["id"]]["is_correct"] == "false"]
    assert wrong
    for r in wrong:
        assert DEMO_ANSWERS[r["id"]] not in r.values(), r["id"]
    # задача из примеров ученика (/demo/samples, f′(2) для (5x − 1)^2) в файле без ответа 90
    row = next(r for r in demo if r["id"] == "2")
    assert "(5x − 1)^2" in row["task"] and "90" not in row.values()


def test_demo_class_check(client):
    raw = (WEB / "teacher.demo.csv").read_bytes()
    r = client.post("/class/check", content=raw, headers={"Content-Type": "text/csv"})
    assert r.status_code == 200
    s = r.json()["summary"]
    assert s["total"] == s["checked"] > 0
    assert len(s["top_errors"]["items"]) >= 3
    assert any(st["needs_help"] for st in s["students"]) and not all(st["needs_help"] for st in s["students"])
    rep = client.post("/class/check?format=csv&sep=semicolon&ui_lang=kk", content=raw,
                      headers={"Content-Type": "text/csv"})
    assert rep.status_code == 200 and rep.content.startswith(b"\xef\xbb\xbf")


def test_linked_with_tutor_site():
    """Кабинет и репетитор — один продукт: переходы в обе стороны."""
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    assert 'class="brand" href="/"' in html
    # вторая ссылка открывает репетитора в режиме учителя: там видны «Задача учителя» и история
    assert 'class="back-link" href="/?teacher=1"' in html
    assert 'href="/web/teacher.html"' in (WEB / "index.html").read_text(encoding="utf-8")
    assert "/web/teacher.html#lessons" in (WEB / "class.js").read_text(encoding="utf-8")


def test_lessons_journal_reads_class_log():
    """«Занятия на этом компьютере» читают журнал class.js и знают те же исходы задач."""
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    cls = (WEB / "class.js").read_text(encoding="utf-8")
    assert "const CLASS_KEY = 'tutor.class'" in js and 'const KEY = "tutor.class"' in cls
    ours = re.search(r"const ST_ORDER = \[(.*?)\]", js).group(1).replace("'", '"')
    theirs = re.search(r"const STATUSES = \[(.*?)\]", cls).group(1)
    assert ours.replace(" ", "") == theirs.replace(" ", "")
    # готовые итоги не отправляются на проверку: в блоке занятий нет запросов к серверу
    block = js[js.index("// ---------- Занятия на этом компьютере"):js.index("// ---------- Отчёт CSV и печать")]
    assert "fetch(" not in block
    assert '<script src="/web/phrases.js"></script>' in (WEB / "teacher.html").read_text(encoding="utf-8")


def test_design_tokens_and_motion():
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    root = css[css.index(":root {"):css.index("}", css.index(":root {"))]
    for token in ("--bg", "--card", "--text", "--muted", "--accent", "--accent-2", "--ok", "--warn", "--radius"):
        assert token + ":" in root, token
    assert "Menlo" in root and "SFMono-Regular" in root, "кикеры — системный моноширинный стек"
    assert "prefers-reduced-motion" in css and "@media print" in css
    assert "substance" not in css and "brand-drop" not in css


def test_help_first_list_without_places_or_percent():
    """«Кому помочь первым»: список по возрастанию доли верных, «верно 1 из 3», без мест и процентов."""
    d = dictionaries()
    assert {"help_title", "help_of", "err_of"} <= d["ru"] & d["kk"]
    assert not {"place", "place_shared"} & (d["ru"] | d["kk"])
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    body = js[js.index("function renderRating"):js.index("function renderStudents")]
    assert "pct(" not in body and "place" not in body
    assert 'id="help-first"' in (WEB / "teacher.html").read_text(encoding="utf-8")


def test_failed_upload_clears_previous_report():
    """Новый файл не прочитался (нет колонок, сеть) — отчёт, имя и источник «Скачать отчёт CSV» прошлого
    файла убираются: ошибка не стоит над отчётом, который к выбранному файлу не относится."""
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    fn = js[js.index("async function check(body, name)"):]
    fn = fn[: fn.index("\n  }\n")]
    # все ветки ошибки идут через fail(): сеть — ключом словаря, ответ сервера — текстом вместе с файлом
    assert fn.count("fail(") == 3 and "{ text: msg, body }" in fn
    assert "clearReport();" in fn and "state.input = prev" not in fn
    clear = js[js.index("function clearReport()"):js.index("async function check(body, name)")]
    for part in ("state.data = null;", "state.input = null;", "$('file-name').textContent = '';",
                 "$('report').hidden = true;", "renderExtras();"):
        assert part in clear, part


def test_status_line_follows_language():
    """Строка состояния хранится ключом с параметрами и перерисовывается в applyLang; текст ошибки файла
    от сервера при смене языка запрашивается заново с новым ui_lang. В #status напрямую никто не пишет."""
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    apply = js[js.index("function applyLang()"):js.index("function setLang(")]
    assert "drawStatus();" in apply and "reaskStatus();" in apply
    assert js.count("$('status').textContent") == 0
    reask = js[js.index("async function reaskStatus()"):js.index("function setBusy(")]
    assert "'/class/check?ui_lang=' + state.lang" in reask and "state.status === s" in reask
    assert not re.search(r"setBusy\([^)]*t\(", js), "в setBusy передаётся ключ, а не готовый текст"


def test_donut_big_number_alone_total_on_second_line():
    """Кольцо «Сводка по классу»: крупно только число верных, «из скольких» — мелкой второй строкой.
    kk-подпись «15 ішінен 7» крупным шрифтом была шире кольца."""
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    for lang, small in (("ru", "верно из {t}"), ("kk", "{t} ішінен дұрыс")):
        body = js[js.index("\n    " + lang + ": {"):]
        assert re.search(r"^      donut_big: '\{c\}',$", body, re.M)
        assert re.search(r"^      donut_small: '" + re.escape(small) + "',$", body, re.M)
    fn = js[js.index("function renderDonut"):js.index("function renderSummary")]
    assert "t('donut_small', { c: s.correct, t: s.total })" in fn


def test_topbar_sections_wrap_instead_of_scrolling_on_desktop():
    """Кабинет 721–1800 px: разделы — отдельной строкой под панелью с переносом, без прокрутки вбок
    (на 1280/1366 «Журнал» обрезался, на kk — и «Сабақтар», «Жұптар»)."""
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    assert "@media screen and (max-width: 1800px) {\n  .topbar {\n    flex-wrap: wrap;" in css
    shell = (WEB / "shell.css").read_text(encoding="utf-8")
    block = shell[shell.index("/* 721–1800 px: разделы"):]
    block = block[: block.index("\n}\n")]
    assert "flex-wrap: wrap" in block and "overflow: visible" in block


def test_topbar_sections_margin_matches_bar_padding_721_800():
    """721–800 px: у панели поля 14 px (web/shell.css) — строка разделов выходит за них на 14 px, не на 16
    (иначе страница на 2 px шире экрана)."""
    shell = (WEB / "shell.css").read_text(encoding="utf-8")
    assert ".top, .topbar { padding: 8px 14px;" in shell
    block = shell[shell.index("@media (min-width: 721px) and (max-width: 800px) {"):]
    assert ".topbar .nav { margin: 4px -14px 0; padding: 0 14px; }" in block[: block.index("\n}\n")]


def test_lang_buttons_44px_on_phone():
    """Кабинет, тренажёр, «Готов к уроку» на телефоне: кнопки «Рус/Қаз» — 44 px, рамка группы — вокруг них."""
    shell = (WEB / "shell.css").read_text(encoding="utf-8")
    block = shell[shell.index("/* кабинет, тренажёр, «Готов к уроку»: сами кнопки «Рус/Қаз»"):]
    block = block[: block.index("\n}\n")]
    assert ".topbar .lang { height: 46px; }" in block
    assert ".topbar .lang button { height: 44px; min-height: 44px !important; }" in block


def test_lessons_zero_cells_without_opacity():
    """Нули в таблице занятий: цвет --muted без opacity (с opacity 0.6 контраст был 2.9 и 3.7)."""
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    body = css[css.index(".lessons-table td.zero {"):]
    body = body[: body.index("}")]
    assert "color: var(--muted);" in body and "opacity" not in body


def test_btn_link_uses_accent_text_color():
    """«Открыть репетитора →» — цвет --accent-text (тёмная тема: #93adff), а не --accent (4.3 на тёмном фоне)."""
    css = (WEB / "teacher.css").read_text(encoding="utf-8")
    body = css[css.index(".btn-link {\n  font-weight: 600;"):]
    assert "color: var(--accent-text);" in body[: body.index("}")]


def test_student_card_records_carry_task_language():
    """Карточка ученика: текст задачи, «что увидел репетитор», шаги и вопрос — с lang задачи (kk на ru-странице
    читается диктором по-казахски); заголовки блоков остаются на языке интерфейса."""
    js = (WEB / "teacher.js").read_text(encoding="utf-8")
    fn = js[js.index("$('records').innerHTML = rows"):js.index("function render()")]
    assert "const tl = r.language === 'kk' || r.language === 'ru' ? ' lang=\"' + r.language + '\"' : '';" in fn
    for part in ("'</h3><p' + tl + '>' + esc(a.diagnosis)", "'</h3><ol' + tl + '>'",
                 "'</h3><p' + tl + '>' + esc(a.check_question)", "<span' + tl + '>' + esc(r.task)"):
        assert part in fn, part


def test_hero_title_without_duplicate_eyebrow():
    """Над заголовком кабинета нет надписи, повторяющей его («кабинет учителя» / «Кабинет учителя»)."""
    html = (WEB / "teacher.html").read_text(encoding="utf-8")
    hero = html[html.index('<section class="page-hero"'):html.index('id="hero-title"')]
    assert "eyebrow" not in hero

"""Новые функции описаны в README и в профильном документе, а пути и подписи в них настоящие.

Для каждой функции: README.md и профильный документ называют её и файл с кодом; подпись кнопки,
которую документы цитируют, есть в коде. Пути к файлам репозитория, упомянутые в README.md и
docs/**/*.md (в ссылках Markdown, в `коде` и простым текстом), существуют. Таблица страниц web/
в docs/ARCHITECTURE.md совпадает с тем, что страницы подключают, и называет каждый файл web/.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

README = "README.md"
PRACTICE = "docs/PRACTICE.md"
CLASS_MODE = "docs/CLASS_MODE.md"
STUDENT_PAGE = "docs/demo/README_PARTS.md"
QA = "docs/pitch/QA.md"

# функция: (слова, которые должны быть в документах, профильный документ, файл с кодом, подписи из кода)
FEATURES = {
    "тетрадь ошибок": (["Тетрадь ошибок", "1 д", "3 д"], PRACTICE, "web/practice.js",
                       ["Тетрадь ошибок", "Решить снова"]),
    "освоено по теме": (["«Освоено»"], PRACTICE, "web/practice.js", ["Освоено", "можно идти дальше"]),
    "цель на сегодня": (["«Цель на сегодня"], PRACTICE, "web/practice.js", ["Цель на сегодня: 3 задачи"]),
    "листок для печати": (["Листок для печати", "GET /courses/{name}/tasks"], CLASS_MODE, "web/teacher.js",
                          ["Листок для печати", "Ключ ответов у учителя."]),
    "было → стало": (["«Было → стало»", "с первой попытки", "трёх"], CLASS_MODE, "web/teacher.js",
                     ["Было → стало"]),
    "вопрос классу": (["«Вопрос классу»", "/web/poll.html"], CLASS_MODE, "web/poll.js",
                      ["Вопрос классу", "Показать классу", "типичная ошибка"]),
    "крупный шрифт": (["A− / A+", "zhol.textsize"], STUDENT_PAGE, "web/app.js",
                      ["Размер текста", "Обычный", "Крупный", "Очень крупный"]),
    "читать вслух": (["«Читать вслух»", "speechSynthesis"], STUDENT_PAGE, "web/app.js",
                     ["Читать вслух", "Остановить"]),
    "мягкие слова об ошибке": (["Пока не сходится"], STUDENT_PAGE, "web/phrases.js",
                               ["Пока не сходится", "Әзірге"]),
}

DOCS = [README, PRACTICE, CLASS_MODE, STUDENT_PAGE, QA]


def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def code_text(rel: str) -> str:
    # подписи интерфейса лежат либо в самом файле, либо в общем словаре фраз
    out = text(rel)
    if rel == "web/app.js":
        out += text("web/phrases.js") + text("web/index.html")
    return out


@pytest.mark.parametrize("name", sorted(FEATURES))
@pytest.mark.parametrize("which", ["readme", "profile"])
def test_feature_described(name: str, which: str):
    words, profile, code, _ = FEATURES[name]
    doc = README if which == "readme" else profile
    body = text(doc)
    for w in words:
        assert w in body, f"{doc}: нет «{w}» ({name})"
    assert code in body, f"{doc}: не назван файл {code} ({name})"


@pytest.mark.parametrize("name", sorted(FEATURES))
def test_quoted_labels_exist_in_code(name: str):
    _, _, code, labels = FEATURES[name]
    src = code_text(code)
    for label in labels:
        assert label in src, f"{code}: нет подписи «{label}», а документы её цитируют ({name})"


def test_pitch_qa_has_return_to_mistakes():
    body = text(QA)
    assert "Как ученик возвращается к своим ошибкам?" in body
    n = len(re.findall(r"^\*\*\d+\. ", body, re.M))
    assert f": {n} вероятных" in body.splitlines()[0], "число вопросов в заголовке QA.md не совпадает со списком"


def test_no_stale_wrong_line():
    # старая формулировка тона «Кратко» заменена мягкой; документы её не цитируют
    for doc in DOCS:
        assert "Неверно. Новый разбор" not in text(doc), doc


MD_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>#?]+)")
CODE_SPAN = re.compile(r"`([^`\n]+)`")
TOP = ("web/", "app/", "tests/", "docs/", "courses/", "scripts/", "bench/", "kaggle/", "reports/", "data/")
# файлы, которые пишут скрипты репозитория при запуске (в git их нет): README называет их как результат
GENERATED = {"data/synth/synth_train.csv", "reports/speed.json", "docs/img/demo.mp4", "docs/img/demo.gif"}
FILE_LIKE = re.compile(r"^/?(?:" + "|".join(re.escape(t) for t in TOP) + r")[\w./-]*\.\w+$")
# путь простым текстом: не часть адреса (/web/…, http://…/web/…) и не часть другого пути
PLAIN_PATH = re.compile(r"(?<![\w/.:-])(?:" + "|".join(re.escape(t) for t in TOP) + r")[\w./-]*\.[A-Za-z]\w*")
ALL_DOCS = [README] + sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").rglob("*.md"))


def mentioned_paths(rel: str):
    base = (ROOT / rel).parent
    body = text(rel)
    for m in MD_LINK.finditer(body):
        target = m.group(1)
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
            continue
        yield target, (base / target).resolve()
    for m in CODE_SPAN.finditer(body):
        span = m.group(1).strip()
        if FILE_LIKE.match(span) and "<" not in span and "{" not in span and span not in GENERATED:
            yield span, ROOT / span.lstrip("/")
    plain = CODE_SPAN.sub("", MD_LINK.sub("", body))
    for m in PLAIN_PATH.finditer(plain):
        path = m.group(0).rstrip(".")
        if path not in GENERATED:
            yield path, ROOT / path


@pytest.mark.parametrize("doc", ALL_DOCS)
def test_mentioned_paths_exist(doc: str):
    missing = [p for p, full in mentioned_paths(doc) if not full.exists()]
    assert not missing, f"{doc}: нет файлов {missing}"


ARCH = "docs/ARCHITECTURE.md"
WEB = ROOT / "web"
WEB_FILE = re.compile(r"`(?:/web/)?([\w.-]+\.(?:js|css|html|json|csv|webmanifest))`")


def web_section() -> str:
    body = text(ARCH)
    return body[body.index("## Веб-страницы"):]


def page_tags(page: str) -> set[str]:
    html = (WEB / page).read_text(encoding="utf-8")
    refs = re.findall(r'<script[^>]*\ssrc="([^"]+)"', html) + re.findall(r'<link[^>]*\shref="([^"]+\.css)"', html)
    return {r.rsplit("/", 1)[-1] for r in refs if not r.startswith(("data:", "http"))}


def test_architecture_names_every_web_file():
    named = set(WEB_FILE.findall(web_section()))
    on_disk = {p.name for p in WEB.iterdir() if p.is_file()}
    assert not named - on_disk, f"{ARCH}: в web/ нет файлов {sorted(named - on_disk)}"
    assert not on_disk - named, f"{ARCH}: раздел «Веб-страницы» не называет {sorted(on_disk - named)}"


def test_architecture_page_rows_match_tags():
    rows = [r for r in web_section().splitlines() if r.startswith("| `/")]
    pages = {WEB_FILE.findall(r.split("|")[1])[-1]: r for r in rows}
    assert set(pages) == {p.name for p in WEB.glob("*.html")}, f"{ARCH}: страницы в таблице и в web/ не совпадают"
    for page, row in pages.items():
        cells = row.split("|")[2:4]  # скрипты и стили
        listed = set(WEB_FILE.findall("|".join(cells)))
        assert listed == page_tags(page), f"{ARCH}: {page}: в таблице {sorted(listed ^ page_tags(page))} не как в разметке"


def test_plain_path_check_catches_missing_file():
    body = "Код в web/nope.js и web/app.js; адрес /web/gone.html и http://x/web/gone2.html не пути."
    found = [m.group(0) for m in PLAIN_PATH.finditer(body)]
    assert found == ["web/nope.js", "web/app.js"]

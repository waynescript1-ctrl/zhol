"""README.md говорит правду о сайте и командах и не содержит рабочих пометок.

Дополняет test_docs_features.py (функции из списка и их подписи) и test_docs_links.py (ссылки
на файлы): здесь — все подписи в «ёлочках» из разделов о сайте, цели make, ключи localStorage,
адреса страниц, оглавление, ширина таблиц и заглушки вне меток <!--n:…-->.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")

# разделы README о сайте: каждая подпись в «ёлочках» в них — текст интерфейса из web/
SITE_SECTIONS = ["Проверить за 5 минут", "Для ученика", "Для учителя", "Показ за 1 минуту",
                 "Русский и казахский", "Без интернета"]
# «ёлочки» в этих разделах, которые не подпись интерфейса: ссылки на разделы README,
# падежные формы названий и слово, которого на сайте нарочно нет
NOT_LABELS = {
    "Ограничения": "ссылка на раздел README",
    "Показ за 1 минуту": "ссылка на раздел README",
    "Вопроса классу": "падеж от «Вопрос классу»",
    "Неверно": "README говорит, что этого слова вместо разбора нет",
}

MARK = re.compile(r"<!--n:[\w.-]+-->.*?<!--/n-->", re.S)
CODE_SPAN = re.compile(r"`[^`\n]*`")


def web_text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "web").glob("*.*"))
                     if p.suffix in {".js", ".html", ".css", ".json", ".webmanifest"})


WEB = web_text()


def section(title: str) -> str:
    m = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", README, re.S | re.M)
    assert m, f"в README нет раздела «{title}»"
    return m.group(1)


def without_code(md: str) -> str:
    md = re.sub(r"^```.*?^```", "", md, flags=re.S | re.M)
    return CODE_SPAN.sub("", md)


def site_labels() -> list[str]:
    out = []
    for title in SITE_SECTIONS:
        for q in re.findall(r"«([^»\n]+)»", section(title)):
            q = q.rstrip("…").strip()
            if q not in NOT_LABELS:
                out.append(q)
    return sorted(set(out))


def make_targets() -> set[str]:
    return set(re.findall(r"^([A-Za-z0-9_-]+):", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M))


def test_site_sections_exist_in_order():
    heads = re.findall(r"^## (.+)$", README, re.M)
    order = ["Запуск за 3 команды", "Проверить за 5 минут", "Для ученика", "Для учителя", "Без интернета",
             "Обучение", "Структура репозитория", "Документация", "Ограничения"]
    pos = [heads.index(h) for h in order]
    assert pos == sorted(pos), heads


@pytest.mark.parametrize("label", site_labels())
def test_quoted_label_is_in_web(label: str):
    assert label in WEB, f"README цитирует «{label}», а в web/ такой подписи нет"


def test_not_labels_are_still_quoted():
    # исключения из списка выше ещё встречаются в README: устаревшее исключение надо убрать
    quoted = set()
    for title in SITE_SECTIONS:
        quoted |= {q.rstrip("…").strip() for q in re.findall(r"«([^»\n]+)»", section(title))}
    assert set(NOT_LABELS) <= quoted, set(NOT_LABELS) - quoted


def test_word_not_on_site_is_absent():
    assert "«Неверно»" not in WEB and "'Неверно'" not in WEB and '"Неверно"' not in WEB


def test_make_targets_exist():
    used = set(re.findall(r"\bmake ([a-z][a-z0-9-]*)", README))
    assert used, "README не называет ни одной цели make"
    missing = used - make_targets()
    assert not missing, f"README называет цели make, которых нет в Makefile: {sorted(missing)}"


def test_storage_keys_exist_in_web():
    keys = set(re.findall(r"`((?:zhol|tutor)\.[\w.]+)`", README))
    assert keys, "README не называет ключей localStorage"
    for k in keys:
        assert k in WEB, f"ключа {k} нет в web/"


def test_page_addresses_exist():
    pages = set(re.findall(r"/web/([\w.-]+\.html)", README))
    assert {"teacher.html", "poll.html", "ready.html"} <= pages
    for p in pages:
        assert (ROOT / "web" / p).is_file(), p
    for param in re.findall(r"\?((?:tour|projector|teacher)=\d)", README):
        name = param.split("=")[0]
        assert re.search(rf"[\"'?&]{name}[\"'=]", WEB), param


def anchor(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def test_toc_points_to_headings():
    toc = section("Содержание")
    anchors = re.findall(r"\]\(#([^)]+)\)", toc)
    heads = {anchor(h) for h in re.findall(r"^#{2,3} (.+)$", without_code(README), re.M)}
    missing = [a for a in anchors if a not in heads]
    assert not missing, missing
    assert len(anchors) >= 10


def test_toc_lists_every_section():
    # каждый раздел второго уровня есть в оглавлении (кроме самого оглавления)
    anchors = set(re.findall(r"\]\(#([^)]+)\)", section("Содержание")))
    heads = [h for h in re.findall(r"^## (.+)$", without_code(README), re.M) if h.strip() != "Содержание"]
    missing = [h for h in heads if anchor(h) not in anchors]
    assert not missing, f"разделов нет в оглавлении README: {missing}"


def test_no_empty_headings():
    lines = README.splitlines()
    heads = [i for i, x in enumerate(lines) if re.match(r"#{1,4} ", x)]
    for a, b in zip(heads, heads[1:] + [len(lines)]):
        body = "\n".join(lines[a + 1:b]).strip()
        level_a = len(lines[a].split(" ")[0])
        nested = b < len(lines) and len(lines[b].split(" ")[0]) > level_a
        assert body or nested, f"пустой раздел: {lines[a]}"


def test_tables_have_even_rows():
    prose = re.sub(r"^```.*?^```", "", README, flags=re.S | re.M)
    for block in re.findall(r"(?:^\|.*\|\n)+", prose, re.M):
        widths = {len(re.findall(r"(?<!\\)\|", CODE_SPAN.sub("``", row))) for row in block.splitlines()}
        assert len(widths) == 1, block.splitlines()[0]


def test_placeholders_only_inside_marks():
    outside = without_code(MARK.sub("", README))
    found = re.findall(r"\[(?:ЦИФРА|ССЫЛКА|КВАНТ|РАЗДЕЛ[^\]]*|ПРОВЕРИТЬ|TBD)\]", outside)
    assert not found, found
    assert "](#)" not in outside and "]()" not in outside


def test_no_work_notes():
    text = MARK.sub("", README)
    for bad in ["/Users/", "/private/tmp", "TODO", "FIXME", "XXX", "ссылка будет", "F2b"]:
        assert bad not in text, bad
    assert not re.search(r"\bF3\b", text)


def test_no_banned_words():
    spec = importlib.util.spec_from_file_location("method_doc", ROOT / "tests" / "test_method_doc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    low = README.lower()
    hits = [w for w in mod.FORBIDDEN if w in low]
    assert not hits, hits


def test_release_downloads_match_release_link():
    # команды скачивания и ссылка на релиз называют один и тот же тег; сумма записана целиком
    tags = set(re.findall(r"zhol/releases/tag/([\w.-]+)", README))
    downloads = set(re.findall(r"zhol/releases/download/([\w.-]+)/", README))
    assert tags and downloads and downloads <= tags, (tags, downloads)
    assert re.search(r"SHA-256 `model\.gguf`[^\n]*`[0-9a-f]{64}`", README)

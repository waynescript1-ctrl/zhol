"""README.md говорит правду о сайте и командах и не содержит рабочих пометок.

Дополняет test_docs_features.py (функции из списка и их подписи) и test_docs_links.py (ссылки
на файлы): здесь — все подписи в «ёлочках» на первом экране и в разделах о сайте, команды первого экрана,
цели make, ключи localStorage, адреса страниц, оглавление, якоря, ширина таблиц и заглушки вне
меток <!--n:…-->.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")

# первый экран и разделы README о сайте: каждая подпись в «ёлочках» в них — текст интерфейса из web/
SITE_SECTIONS = ["Проверить за 5 минут", "Для ученика", "Для учителя", "Показ за 1 минуту",
                 "Русский и казахский", "Без интернета"]
# «ёлочки» в этих местах, которые не подпись интерфейса: падежные формы названий, слово, которого
# на сайте нарочно нет, и прежняя подпись кнопки на старом снимке экрана
NOT_LABELS = {
    "Вопроса классу": "падеж от «Вопрос классу»",
    "Неверно": "README говорит, что этого слова вместо разбора нет",
    "Сократ": "подпись снимка на первом экране называет прежнюю подпись кнопки",
}
# [«Название»](#якорь) — ссылка на раздел README, а не подпись интерфейса
SECTION_LINK = re.compile(r"\[«[^»\n]+»\]\(#[^)]+\)")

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


def intro() -> str:
    # первый экран и всё до первого раздела второго уровня
    return README.split("\n## ", 1)[0]


def site_texts() -> list[str]:
    return [intro()] + [section(title) for title in SITE_SECTIONS]


def without_code(md: str) -> str:
    md = re.sub(r"^```.*?^```", "", md, flags=re.S | re.M)
    return CODE_SPAN.sub("", md)


def site_labels() -> list[str]:
    out = []
    for text in site_texts():
        for q in re.findall(r"«([^»\n]+)»", SECTION_LINK.sub("", text)):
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
    for text in site_texts():
        quoted |= {q.rstrip("…").strip() for q in re.findall(r"«([^»\n]+)»", SECTION_LINK.sub("", text))}
    assert set(NOT_LABELS) <= quoted, set(NOT_LABELS) - quoted


def test_word_not_on_site_is_absent():
    assert "«Неверно»" not in WEB and "'Неверно'" not in WEB and '"Неверно"' not in WEB


def test_first_screen_runs_the_same_commands():
    # первый экран: команды запуска стоят до таблицы цифр и оглавления и дословно совпадают
    # с командами раздела «Запуск за 3 команды»
    fence = re.compile(r"^```bash\n(.*?)^```", re.S | re.M)
    first, full = fence.findall(intro()), fence.findall(section("Запуск за 3 команды"))
    assert first and full and first[0] == full[0], "команды первого экрана расходятся с разделом запуска"
    assert intro().index(first[0]) < intro().index("| Цифры проекта")
    assert README.splitlines().index("docker build -t team-image .") < 30, "команды запуска ушли с первого экрана"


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


def test_anchor_links_resolve():
    # якоря внутри README и ссылки вида README.md#… из docs/ ведут на заголовки README
    heads = {anchor(h) for h in re.findall(r"^#{1,4} (.+)$", without_code(README), re.M)}
    bad = [a for a in re.findall(r"\]\(#([^)]+)\)", without_code(README)) if unquote(a) not in heads]
    readme = (ROOT / "README.md").resolve()
    for doc in sorted((ROOT / "docs").rglob("*.md")):
        for target in re.findall(r"\]\(([^)\s]*README\.md#[^)\s]+)\)", doc.read_text(encoding="utf-8")):
            path, _, frag = target.partition("#")
            if (doc.parent / path).resolve() == readme and unquote(frag) not in heads:
                bad.append(f"{doc.relative_to(ROOT).as_posix()}: {target}")
    assert not bad, f"якоря без заголовка в README: {bad}"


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

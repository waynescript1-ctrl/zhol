"""docs/METHOD.md («Методика»): файл есть, README на него ссылается, упомянутые файлы
и функции существуют в репозитории, запрещённых слов нет.

Функции в METHOD.md пишутся в обратных кавычках со скобками: `remove_leaks()`.
Существование проверяет `git grep` по коду (app/, web/), не по документации."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
METHOD = ROOT / "docs" / "METHOD.md"
README = ROOT / "README.md"

FORBIDDEN = ["жюри", "хакатон", "конкурс", "баллы", "проверяющ", "ревью", "оценка проекта",
             "исправили замечания"]
SOURCES = ["Hattie & Timperley (2007)", "Dweck (2006)", "Kluger & DeNisi (1996)",
           "Roediger & Karpicke (2006)", "Cepeda et al. (2006)", "Bloom (1968)"]


def text() -> str:
    return METHOD.read_text(encoding="utf-8")


def funcs(md: str) -> list[str]:
    return sorted(set(re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)\(\)`", md)))


def paths(md: str) -> list[str]:
    """Пути из ссылок Markdown и из обратных кавычек вида `web/app.js`."""
    out = set()
    for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", md):
        if not re.match(r"^[a-z]+:", target):
            out.add((METHOD.parent / target).resolve().relative_to(ROOT).as_posix())
    for p in re.findall(r"`((?:app|web|tests|docs|prompts)/[\w./-]+)`", md):
        out.add(p)
    return sorted(out)


def git_grep(word: str, pattern: str | None = None) -> list[str]:
    """Строки app/ и web/ (файлы под git), где есть word; pattern — ещё и регулярка по строке."""
    r = subprocess.run(["git", "grep", "-n", "-F", word, "--", "app", "web"],
                       cwd=ROOT, capture_output=True, encoding="utf-8")
    lines = r.stdout.splitlines()
    return [x for x in lines if re.search(pattern, x)] if pattern else lines


def test_method_exists_and_has_sections():
    md = text()
    assert md.startswith("# Методика: как Жол разговаривает с учеником")
    # ограничения проекта — одним списком в README; METHOD.md ссылается на него
    assert "## Ограничения" not in md
    assert "](../README.md#ограничения)" in md
    limits = README.read_text(encoding="utf-8").split("\n## Ограничения\n", 1)[1].split("\n## ", 1)[0]
    assert "не измерен" in limits and "Пилота" in limits


def test_readme_links_method():
    readme = README.read_text(encoding="utf-8")
    assert "](docs/METHOD.md)" in readme
    doc = readme.split("## Документация", 1)[1].split("\n## ", 1)[0]
    assert "](docs/METHOD.md)" in doc


def test_sources_cited():
    md = text()
    for s in SOURCES:
        assert s in md, s


@pytest.mark.skipif(not shutil.which("git"), reason="нужен git")
def test_functions_exist():
    names = funcs(text())
    assert "remove_leaks" in names and "renderHint" in names
    for name in names:
        defined = rf"(function|def)\s+{name}\b|\b{name}\s*[:=]|\b{name}\s*\([^)]*\)\s*\{{"
        assert git_grep(name, defined), name


def test_paths_exist():
    ps = paths(text())
    assert "web/phrases.js" in ps and "app/tutor.py" in ps
    for p in ps:
        assert (ROOT / p).exists(), p


@pytest.mark.skipif(not shutil.which("git"), reason="нужен git")
def test_code_names_exist():
    """Ключи и константы в обратных кавычках, на которые ссылается документ, есть в коде."""
    md = text()
    for name in ["window.TONE", "check_question", "FALLBACK_CORRECT", "STEPS = [1, 3]", "zhol.mistakes.v1",
                 "sure_wrong", "socOpen", "socAgain", "notYet", "diagIntro", "takeawayAsk", "mk_next", "mk_done"]:
        assert f"`{name}`" in md, name
        assert git_grep(name), name


def test_quoted_phrases_match_code():
    """Цитаты фраз в документе — дословно из web/ и app/."""
    code = "".join((ROOT / f).read_text(encoding="utf-8")
                   for f in ["web/phrases.js", "web/practice.js", "app/tutor.py"])
    for phrase in ["Пока не сходится. Разберём этот вариант.", "Как ты оцениваешь свой ответ?",
                   "Қаншалықты сенімдісің?", "Пока неверно", "Әзірге дұрыс емес", "Решено без подсказок.",
                   "Есеп кеңессіз шығарылды.", "Пока не сходится.",
                   "Почему выбранный тобой способ решения подходит именно к этой задаче?"]:
        assert phrase in text(), phrase
        assert phrase in code, phrase


def test_no_forbidden_words():
    for path in (METHOD, ROOT / "docs" / "AI_TOOLS.md"):
        low = path.read_text(encoding="utf-8").lower()
        for w in FORBIDDEN:
            assert w not in low, (path.name, w)


def test_mastery_section_matches_code():
    """Раздел про «Освоено» описывает то, что есть в тренажёре: три задачи подряд."""
    js = (ROOT / "web" / "practice.js").read_text(encoding="utf-8")
    assert "const NEED = 3" in js and "Меңгерілді" in js
    assert "## 8. «Освоено» по теме" in text() and "`NEED = 3`" in text()


def test_no_praise_of_person_in_practice():
    js = (ROOT / "web" / "practice.js").read_text(encoding="utf-8").lower()
    for w in ("молодец", "жарайсың", "умница"):
        assert w not in js, w

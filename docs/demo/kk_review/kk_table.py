"""Общее для extract.py и summarize.py: колонки таблицы, CSV, Markdown, итог.

Только стандартная библиотека Python.
"""

from __future__ import annotations

import csv
import html
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MD = ROOT / "docs" / "demo" / "KK_REVIEW.md"

SUBJECTS = {"math": "Математика", "physics": "Физика",
            "chemistry": "Химия", "informatics": "Информатика"}

# Колонки CSV. Первые — из отчёта бенча и data/check.csv, последние четыре заполняет человек.
C_ID = "id"
C_SUBJECT = "предмет"
C_TOPIC = "тема"
C_TASK = "условие"
C_RIGHT = "верный ответ"
C_STUDENT = "ответ ученика"
C_STUDENT_OK = "ответ ученика верный"
C_DIAG = "диагноз модели"
C_STEPS = "шаги модели"
C_CHECK = "вопрос модели"
C_JSON = "JSON"
C_LEAK = "утечка"
C_LANG = "язык"
C_TIME = "время, с"
C_REF_DIAG = "эталон check.csv: диагноз"
C_REF_STEPS = "эталон check.csv: шаги"
C_REF_CHECK = "эталон check.csv: вопрос"
C_VERDICT = "Вердикт (норм/коряво/ошибка)"
C_TYPE = "Тип проблемы"
C_FIX = "Как правильно"
C_AI = "Предварительно ИИ (не носитель)"

COLUMNS = [C_ID, C_SUBJECT, C_TOPIC, C_TASK, C_RIGHT, C_STUDENT, C_STUDENT_OK,
           C_DIAG, C_STEPS, C_CHECK, C_JSON, C_LEAK, C_LANG, C_TIME,
           C_REF_DIAG, C_REF_STEPS, C_REF_CHECK,
           C_VERDICT, C_TYPE, C_FIX, C_AI]
HUMAN_COLUMNS = [C_VERDICT, C_TYPE, C_FIX, C_AI]

VERDICTS = ("норм", "коряво", "ошибка")
PROBLEM_TYPES = ("калька с русского", "порядок слов", "термин", "грамматика",
                 "русские слова", "неверный смысл", "другое")

SUMMARY_BLOCK = "summary"
TABLE_BLOCK = "table"
META_BLOCK = "meta"


def norm_verdict(value: str) -> str:
    """'норм' / 'коряво' / 'ошибка'; '' — не заполнено; '?' — не распознано."""
    v = (value or "").strip().lower()
    if not v:
        return ""
    if v.startswith(("норм", "ok", "ок")):
        return "норм"
    if v.startswith("коряв"):
        return "коряво"
    if v.startswith("ошиб"):
        return "ошибка"
    return "?"


def split_types(value: str) -> list[str]:
    return [t.strip().lower() for t in re.split(r"[;,]", value or "") if t.strip()]


# ---------- CSV ----------

def write_csv(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig: Excel и Numbers тогда открывают кириллицу и казахские буквы без порчи.
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in records:
            w.writerow({c: r.get(c, "") for c in COLUMNS})


def read_csv(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    first = text.splitlines()[0] if text else ""
    delim = ";" if first.count(";") > first.count(",") else ","  # Excel с русской локалью пишет ';'
    rows = list(csv.DictReader(text.splitlines(keepends=True), delimiter=delim))
    if rows and (C_ID not in rows[0] or C_VERDICT not in rows[0]):
        raise SystemExit(f"{path}: нет колонок «{C_ID}» и «{C_VERDICT}». "
                         f"Ожидаются колонки: {', '.join(COLUMNS)}")
    return [{c: (r.get(c) or "") for c in COLUMNS} for r in rows]


# ---------- Markdown ----------

_MD_SPECIAL = re.compile(r"([\\`*_~\[\]|])")


def md_cell(text: str) -> str:
    """Текст в ячейку Markdown-таблицы: экранирование, переносы строк — <br>."""
    out = []
    for line in (text or "").splitlines() or [""]:
        indent = len(line) - len(line.lstrip(" "))
        line = html.escape(line.strip(), quote=False)
        line = _MD_SPECIAL.sub(r"\\\1", line)
        out.append("&nbsp;" * indent + line)
    return "<br>".join(out)


def _steps(value: str) -> list[str]:
    return [s for s in (value or "").splitlines() if s.strip()]


def render_table(records: list[dict]) -> str:
    if not records:
        return "_Таблица будет заполнена после отчёта финальной модели (`extract.py`)._"
    head = ("| № | id | Предмет, тема | Условие и ответы | Ответ модели | Бенч | "
            "Вердикт | Как правильно | Предварительно ИИ (не носитель) |")
    lines = [head, "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for i, r in enumerate(records, 1):
        student = md_cell(r[C_STUDENT]) + (" (верный)" if r[C_STUDENT_OK] == "да" else "")
        task = (f"{md_cell(r[C_TASK])}<br><br>Верный ответ: {md_cell(r[C_RIGHT])}<br>"
                f"Ответ ученика: {student}")
        steps = "<br>".join(f"{n}. {md_cell(s)}" for n, s in enumerate(_steps(r[C_STEPS]), 1))
        answer = (f"**Диагноз:** {md_cell(r[C_DIAG])}<br>**Шаги:**<br>{steps or '—'}<br>"
                  f"**Вопрос:** {md_cell(r[C_CHECK])}")
        bench = "<br>".join([f"JSON&nbsp;{r[C_JSON] or '—'}", f"утечка&nbsp;{r[C_LEAK] or '—'}",
                             f"язык&nbsp;{r[C_LANG] or '—'}",
                             f"{r[C_TIME]}&nbsp;с" if r[C_TIME] else "время —"])
        verdict = norm_verdict(r[C_VERDICT])
        verdict = r[C_VERDICT].strip() if verdict == "?" else verdict
        if r[C_TYPE].strip():
            verdict = f"{verdict} ({r[C_TYPE].strip()})" if verdict else f"({r[C_TYPE].strip()})"
        lines.append("| " + " | ".join([
            str(i), md_cell(r[C_ID]), f"{md_cell(r[C_SUBJECT])}<br>{md_cell(r[C_TOPIC])}",
            task, answer, bench, md_cell(verdict), md_cell(r[C_FIX]), md_cell(r[C_AI]),
        ]) + " |")
    return "\n".join(lines)


def _pct(k: int, n: int) -> str:
    return f"{k / n * 100:.1f}%" if n else "—"


def render_summary(records: list[dict], source: str = "") -> str:
    """Итог по колонке «Вердикт». Пометки ИИ в счёт не идут."""
    if not records:
        return ("Будет заполнено после отчёта финальной модели. "
                "Проверено носителем: [ЦИФРА: N] из [ЦИФРА: M].")
    m = len(records)
    verdicts = {r[C_ID]: norm_verdict(r[C_VERDICT]) for r in records}
    checked = [r for r in records if verdicts[r[C_ID]] in VERDICTS]
    n = len(checked)
    cnt = Counter(verdicts[r[C_ID]] for r in checked)

    out = [f"**Проверено носителем: {n} из {m}.**", ""]
    if source:
        out += [f"Итог посчитан `summarize.py` из `{source}`.", ""]
    out += ["| Вердикт | Записей | Доля от проверенных |", "| --- | --- | --- |"]
    out += [f"| {v} | {cnt[v]} | {_pct(cnt[v], n)} |" for v in VERDICTS]

    out += ["", "### По предметам", "",
            "| Предмет | Записей kk | Проверено | норм | коряво | ошибка |",
            "| --- | --- | --- | --- | --- | --- |"]
    by_subj: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_subj[r[C_SUBJECT] or "—"].append(r)
    for subj in sorted(by_subj):
        g = by_subj[subj]
        c = Counter(verdicts[r[C_ID]] for r in g)
        out.append(f"| {subj} | {len(g)} | {sum(c[v] for v in VERDICTS)} | "
                   f"{c['норм']} | {c['коряво']} | {c['ошибка']} |")

    out += ["", "### Типичные проблемы", ""]
    bad = [r for r in checked if verdicts[r[C_ID]] in ("коряво", "ошибка")]
    types = Counter(t for r in bad for t in split_types(r[C_TYPE]))
    if types:
        out += ["Метки «Тип проблемы», поставленные носителем языка:", "",
                "| Тип проблемы | Записей |", "| --- | --- |"]
        out += [f"| {md_cell(t)} | {k} |" for t, k in types.most_common()]
        out.append("")
    fixes = [r for r in bad if r[C_FIX].strip()]
    if fixes:
        out += ["Замечания из колонки «Как правильно» (дословно):", ""]
        fixes.sort(key=lambda r: (split_types(r[C_TYPE])[:1] or ["~"], r[C_SUBJECT],
                                  int(r[C_ID]) if r[C_ID].isdigit() else 0))
        for r in fixes:
            tag = ", ".join(x for x in [r[C_SUBJECT], verdicts[r[C_ID]], r[C_TYPE].strip()] if x)
            out.append(f"- id {md_cell(r[C_ID])} ({md_cell(tag)}): {md_cell(r[C_FIX].strip())}")
    if not types and not fixes:
        out.append("Замечаний пока нет.")

    no_fix = [r[C_ID] for r in bad if not r[C_FIX].strip()]
    unknown = [r for r in records if verdicts[r[C_ID]] == "?"]
    ai_notes = sum(1 for r in records if r[C_AI].strip())
    notes = []
    if no_fix:
        notes.append(f"Вердикт «коряво» или «ошибка» без «Как правильно»: id {', '.join(no_fix)}.")
    if unknown:
        notes.append("Вердикт не распознан (нужно «норм», «коряво» или «ошибка»): " + "; ".join(
            f"id {md_cell(r[C_ID])} — «{md_cell(r[C_VERDICT].strip())}»" for r in unknown) + ".")
    if ai_notes:
        notes.append(f"Предварительных пометок ИИ (не носитель): {ai_notes}. В итог не входят.")
    if notes:
        out += ["", "### Что проверить", ""] + [f"- {x}" for x in notes]
    return "\n".join(out)


def _markers(name: str) -> tuple[str, str]:
    return f"<!-- kk:{name} -->", f"<!-- kk:/{name} -->"


def replace_block(text: str, name: str, content: str) -> str:
    start, end = _markers(name)
    block = f"{start}\n{content}\n{end}"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if pattern.search(text):
        return pattern.sub(lambda _: block, text, count=1)
    return text.rstrip("\n") + "\n\n" + block + "\n"


def render_document(records: list[dict], meta: str, summary: str) -> str:
    s, e = _markers(SUMMARY_BLOCK)
    ms, me = _markers(META_BLOCK)
    ts, te = _markers(TABLE_BLOCK)
    return "\n".join([
        "# Проверка казахских ответов модели",
        "",
        "Носитель казахского языка ставит каждому kk-ответу модели вердикт «норм», «коряво» "
        "или «ошибка» и пишет, как правильно. Как заполнять — "
        "[kk_review/README.md](kk_review/README.md), что считать каким вердиктом — "
        "[kk_review/STYLE.md](kk_review/STYLE.md).",
        "",
        "Файл собирают скрипты: `extract.py` строит таблицу из отчёта бенча, "
        "`summarize.py` переносит вердикты из заполненного CSV и считает итог. "
        "Колонка «Предварительно ИИ (не носитель)» — пометки ИИ, не носителя; в итог не входят.",
        "",
        ms, meta, me,
        "",
        "## Итог",
        "",
        s, summary, e,
        "",
        "## Ответы модели на kk-записи",
        "",
        ts, render_table(records), te,
        "",
    ])

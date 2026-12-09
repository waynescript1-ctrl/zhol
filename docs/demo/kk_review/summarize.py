"""Итог проверки казахских ответов по заполненному CSV.

Читает CSV, заполненный носителем (из Excel / Numbers / страницы kk_review.html — кнопка
«Скачать CSV»), и обновляет docs/demo/KK_REVIEW.md:
  - в начале — итог: «Проверено носителем N из M», сколько «норм» / «коряво» / «ошибка»,
    то же по предметам, метки «Тип проблемы» и замечания «Как правильно» дословно;
  - в таблице — вердикты и замечания из CSV.
Проверенной считается запись, у которой в колонке «Вердикт» стоит норм, коряво или ошибка.
Колонка «Предварительно ИИ (не носитель)» в итог не входит.

Пример:
  python3 docs/demo/kk_review/summarize.py ~/Downloads/kk_review_filled.csv

Только стандартная библиотека Python.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kk_table as T  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="?", default="/tmp/kk_review.csv", help="заполненный CSV")
    ap.add_argument("--md", default=str(T.DEFAULT_MD), help="какой Markdown обновить")
    ap.add_argument("--summary-only", action="store_true",
                    help="обновить только итог, таблицу в Markdown не трогать")
    args = ap.parse_args()

    src = Path(args.csv)
    records = T.read_csv(src)
    if not records:
        sys.exit(f"{src}: нет строк.")
    md = Path(args.md)
    text = md.read_text(encoding="utf-8") if md.exists() else T.render_document(
        [], f"Источник: `{src.name}`.", "")
    text = T.replace_block(text, T.SUMMARY_BLOCK, T.render_summary(records, src.name))
    if not args.summary_only:
        text = T.replace_block(text, T.TABLE_BLOCK, T.render_table(records))
    md.write_text(text, encoding="utf-8")

    verdicts = Counter(T.norm_verdict(r[T.C_VERDICT]) for r in records)
    n = sum(verdicts[v] for v in T.VERDICTS)
    print(f"Проверено носителем {n} из {len(records)}: "
          + ", ".join(f"{v} {verdicts[v]}" for v in T.VERDICTS)
          + (f"; не распознано {verdicts['?']}" if verdicts["?"] else "") + ".")
    print(f"Обновлён {md}")


if __name__ == "__main__":
    main()

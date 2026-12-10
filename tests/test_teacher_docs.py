"""Документация кабинета учителя совпадает с кодом: подписи в «ёлочках» из docs/TEACHER.md — строки web/,
прежних подписей (до переделки кабинета) в ней нет, команды в video/README.md — с путями из репозитория."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEACHER = (ROOT / "docs" / "TEACHER.md").read_text(encoding="utf-8")
WEB = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "web").glob("*.*"))
                if p.suffix in {".js", ".html", ".css", ".json"})

# «ёлочки», которые не подпись интерфейса: ссылка на раздел README и подписи браузера, а не «Жол»
NOT_LABELS = {"Ограничения", "Установить", "Добавить на главный экран"}
# шаблон с числом: «Ученик 1», «N из M», «журнал этого компьютера и K файлов» — подпись с подставленным значением
TEMPLATED = re.compile(r"\d|\b[NMK]\b")


def labels(md: str) -> list[str]:
    md = re.sub(r"`[^`\n]*`", "", md)
    return sorted({q.rstrip("…").strip() for q in re.findall(r"«([^»\n]+)»", md)})


def test_teacher_doc_labels_are_web_strings():
    missing = [q for q in labels(TEACHER) if q not in NOT_LABELS and not TEMPLATED.search(q) and q not in WEB]
    assert not missing, missing


def test_teacher_doc_has_no_old_labels():
    for old in ("Этот ПК", "этот ПК", "Разберите с классом", "«Записи»", "Нужна помощь"):
        assert old not in TEACHER, old


def test_teacher_doc_names_current_cabinet_features():
    for label in ("Скачать шаблон CSV", "Ключ ответов (только учителю)", "Печать ключа", "Скрыть имена",
                  "Печать отчёта", "Доля верных, %", "Разбор репетитора", "Репетитор талдауы", "Қолдау керек"):
        assert f"«{label}»" in TEACHER, label
        assert label in WEB, label


def test_video_readme_commands_use_repo_paths():
    text = (ROOT / "video" / "README.md").read_text(encoding="utf-8")
    assert "/private/" not in text and "/tmp/" not in text
    assert "docs/demo/record/record_demo.py" in text and "video/render.py" in text

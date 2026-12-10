"""Каждый класс, id и своя переменная (--x) из стилей главной, опроса, проверки готовности и
подключаемых модулей где-то используется: класс и id — в разметке и скриптах страниц, в слайдах
(docs/pitch/slides.html) или в сценариях съёмки (docs/demo/record/*.py); переменную читает var(--x).

Классы, собираемые в скрипте из строки и значения ("tl-row is-" + kind, `jpath-h-${n}`), считаются
использованными по префиксу: последнее слово строки перед «+» или перед «${».
Файлы teacher.css, practice.css, shell.css, phone.css и live.* здесь не проверяются."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
CSS = ["style", "poll", "ready", "class", "compact", "confid", "errmap", "flow", "glow", "motion",
       "path", "projector", "qr", "think", "tour"]
# Имена, которые нельзя найти поиском по тексту. Сейчас таких нет; добавлять с причиной.
EXCEPTIONS: dict[str, str] = {}


def _read(paths) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in paths)


CORPUS = _read(sorted(WEB.glob("*.html")) + sorted(WEB.glob("*.js")) + [ROOT / "docs/pitch/slides.html"]
               + sorted((ROOT / "docs/demo/record").glob("*.py")))
PREFIXES = {p for p in re.findall(r"([A-Za-z][\w-]*)[\"'`]\s*\+", CORPUS)
            + re.findall(r"([A-Za-z][\w-]*)\$\{", CORPUS) if len(p) >= 3}


def _no_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", " ", css, flags=re.S)


def _selectors(css: str) -> list[str]:
    """Тексты селекторов: всё перед «{», кроме @-правил и кадров анимации."""
    out = []
    for m in re.finditer(r"([^{};]*)\{", _no_comments(css)):
        sel = m.group(1).strip()
        if not sel or sel.startswith("@") or re.fullmatch(r"(from|to|[\d.]+%)(\s*,\s*(from|to|[\d.]+%))*", sel):
            continue
        out.append(re.sub(r"\[[^\]]*\]", "", sel))   # значения атрибутов — не классы
    return out


def _used(name: str) -> bool:
    if re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", CORPUS):
        return True
    return any(name.startswith(p) for p in PREFIXES)


@pytest.mark.parametrize("name", CSS)
def test_classes_and_ids_used(name):
    css = (WEB / f"{name}.css").read_text(encoding="utf-8")
    names = set()
    for sel in _selectors(css):
        names |= {"." + c for c in re.findall(r"\.([A-Za-z_][\w-]*)", sel)}
        names |= {"#" + i for i in re.findall(r"#([A-Za-z_][\w-]*)", sel)}
    unused = sorted(n for n in names if n not in EXCEPTIONS and not _used(n[1:]))
    assert not unused, f"web/{name}.css: нигде не используются {unused}"


ALL_CSS = _no_comments(_read(sorted(WEB.glob("*.css"))))


@pytest.mark.parametrize("name", CSS)
def test_custom_properties_read(name):
    css = _no_comments((WEB / f"{name}.css").read_text(encoding="utf-8"))
    defined = set(re.findall(r"(--[\w-]+)\s*:", css))
    unread = sorted(v for v in defined
                    if not re.search(r"var\(\s*" + re.escape(v) + r"(?![\w-])", ALL_CSS + CORPUS)
                    and not re.search(r"(?<![\w-])" + re.escape(v) + r"(?![\w-])", CORPUS))
    assert not unread, f"web/{name}.css: переменные никто не читает {unread}"


def test_prefix_rule_sees_dynamic_classes():
    """Классы, собранные в скриптах из части строки, распознаются (иначе проверка выше врёт)."""
    for cls in ("em-l1", "is-guess", "jpath-h-1"):
        assert _used(cls), cls

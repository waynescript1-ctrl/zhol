"""Относительные ссылки в README.md и docs/**/*.md ведут на существующие файлы.

Проверяются ссылки Markdown `[текст](путь)`, `![картинка](путь)` и определения `[метка]: путь`.
Внешние адреса (`https:`, `mailto:` и т. п.), якоря внутри файла и сноски `[^x]` не проверяются;
якорь и параметры у ссылки на файл отбрасываются. Код в ``` и `...` пропускается.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parent.parent

INLINE = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
REFDEF = re.compile(r"^\s*\[[^\]^][^\]]*\]:\s*<?(\S+?)>?(?:\s|$)")
CODE_SPAN = re.compile(r"`[^`]*`")
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)


def md_files() -> list[Path]:
    files = [ROOT / "README.md"] if (ROOT / "README.md").exists() else []
    return files + sorted((ROOT / "docs").rglob("*.md"))


def links(path: Path):
    """(номер строки, цель) для каждой относительной ссылки вне кода."""
    fence = None
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = re.match(r"\s*(`{3,}|~{3,})", line)
        if m:
            mark = m.group(1)[0]
            fence = None if fence == mark else (fence or mark)
            continue
        if fence:
            continue
        text = CODE_SPAN.sub("", line)
        targets = [m.group(1) for m in INLINE.finditer(text)]
        ref = REFDEF.match(text)
        if ref:
            targets.append(ref.group(1))
        for t in targets:
            if SCHEME.match(t) or t.startswith(("#", "//")):
                continue
            yield no, t


def broken(path: Path) -> list[str]:
    out = []
    for no, target in links(path):
        rel = unquote(target.split("#", 1)[0].split("?", 1)[0])
        if not rel:
            continue
        dest = ROOT / rel.lstrip("/") if rel.startswith("/") else path.parent / rel
        if not dest.exists():
            out.append(f"{path.relative_to(ROOT).as_posix()}:{no}: {target}")
    return out


@pytest.mark.parametrize("path", md_files(), ids=lambda p: str(p.relative_to(ROOT)))
def test_relative_links_exist(path):
    assert broken(path) == []


def test_checker_finds_broken_and_skips_code(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ok.md").write_text("x", encoding="utf-8")
    md = tmp_path / "docs" / "a.md"
    md.write_text(
        "[есть](ok.md#раздел) [нет](missing.md) ![картинка](img/none.png)\n"
        "[сайт](https://example.com) [якорь](#x) `[в коде](nope.md)`\n"
        "```\n[в блоке](nope2.md)\n```\n"
        "[метка]: ../absent.md\n[^1]: сноска, а не ссылка\n",
        encoding="utf-8")
    assert broken(md) == ["docs/a.md:1: missing.md", "docs/a.md:1: img/none.png", "docs/a.md:6: ../absent.md"]

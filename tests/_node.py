"""Запуск JS в node из тестов одинаково на Windows, macOS и Linux.

`node -e <скрипт>` на Windows падает: лимит командной строки (WinError 206) и кодировка ANSI для
кириллицы. Поэтому скрипт пишется во временный файл в UTF-8, а вывод читается как UTF-8.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path


def run_node(node: str, script: str, args=(), stdin: str | None = None, timeout: float = 60):
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "script.js"
        f.write_text(script, encoding="utf-8")
        return subprocess.run([node, str(f), *map(str, args)], input=stdin, capture_output=True, text=True,
                              encoding="utf-8", timeout=timeout)

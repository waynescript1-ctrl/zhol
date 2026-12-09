"""Окружение для тестов: корень проекта в sys.path и rule-бэкенд без модели."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# app.server создаёт Tutor() при импорте: бэкенд задаём до импорта
os.environ["TUTOR_BACKEND"] = "rule"
os.environ.pop("FEWSHOT_MODE", None)

"""Насколько задача похожа на задачи обучающего набора (data/train.csv).

score(task, subject, language) — максимальный косинус TF-IDF вектора условия к условиям
train.csv того же предмета и языка. Признаки: символьные 3-граммы и слова; цифры сведены
к «0», чтобы задачи одного типа с другими числами были близки. Без внешних библиотек.

Используется режимом TUTOR_UNFAMILIAR_FALLBACK=1 (по умолчанию выключен): на задаче из
незнакомой темы (score ниже порога) Tutor не вызывает модель и отдаёт шаблонный ответ.
Порог и замеры распределения — в комментарии к UNFAMILIAR_THRESHOLD.
"""

from __future__ import annotations

import csv
import math
import os
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = ROOT / "data" / "train.csv"

# Порог по замеру. Знакомые: data/check.csv против индекса train.csv — минимум 0.768, p2 0.892;
# leave-one-out по train.csv (2000 задач) — минимум 0.650, p1 0.813. Незнакомые:
# data/eval/unseen_courses.csv против train.csv — медиана 0.322, p90 0.659 (часть задач курсов
# совпадает с темами train, например перевод из 16-ричной системы, до 1.0);
# data/synth/holdout_topics.csv против train_minus_holdout.csv — максимум 0.403.
# При 0.5: знакомых ниже порога 0 % (check и leave-one-out), незнакомых ниже порога —
# unseen 75.6 %, holdout 100 %. Запас до минимума знакомых — 0.15.
# Переопределяется TUTOR_UNFAMILIAR_THRESHOLD.
UNFAMILIAR_THRESHOLD = 0.5

_DIGITS = re.compile(r"\d+")
_WORD = re.compile(r"[^\W\d_]+|0")


def normalize(text: str) -> str:
    t = str(text or "").lower().replace("ё", "е")
    t = _DIGITS.sub("0", t)
    return " ".join(t.split())


def features(text: str) -> Counter:
    """Символьные 3-граммы (с границами слов) и слова нормализованного текста."""
    t = normalize(text)
    padded = f" {t} "
    feats = Counter(padded[i:i + 3] for i in range(len(padded) - 2))
    feats.update("w:" + w for w in _WORD.findall(t) if len(w) >= 2)
    return feats


def _lang(value) -> str:
    return "kk" if str(value or "").strip().lower().startswith(("kk", "kz", "kaz", "қаз", "каз")) else "ru"


def _subject(value) -> str:
    return str(value or "").strip().lower()


class FamiliarityIndex:
    """TF-IDF индекс условий; группы (предмет, язык) хранят свои обратные списки."""

    def __init__(self, path: Path | str | None = None, rows: list[dict] | None = None):
        if rows is None:
            path = Path(path) if path else DEFAULT_CSV
            rows = []
            if path.exists():
                with path.open(encoding="utf-8", newline="") as f:
                    rows = [r for r in csv.DictReader(f) if (r.get("task") or "").strip()]
        docs = [(features(r["task"]), _subject(r.get("subject")), _lang(r.get("language"))) for r in rows]
        df: Counter = Counter()
        for feats, _, _ in docs:
            df.update(feats.keys())
        n = len(docs)
        self.n_docs = n
        self.idf = {g: math.log((1 + n) / (1 + c)) + 1.0 for g, c in df.items()}
        self._default_idf = math.log(1 + n) + 1.0  # признак, которого нет в индексе
        # (предмет, язык) -> признак -> [(номер документа в группе, вес)]
        self.groups: dict[tuple[str, str], dict[str, list[tuple[int, float]]]] = {}
        self.sizes: Counter = Counter()
        for feats, subj, lang in docs:
            key = (subj, lang)
            vec = self._weights(feats)
            post = self.groups.setdefault(key, {})
            i = self.sizes[key]
            self.sizes[key] += 1
            for g, w in vec.items():
                post.setdefault(g, []).append((i, w))

    def _weights(self, feats: Counter) -> dict[str, float]:
        vec = {g: (1.0 + math.log(c)) * self.idf.get(g, self._default_idf) for g, c in feats.items()}
        norm = math.sqrt(sum(w * w for w in vec.values())) or 1.0
        return {g: w / norm for g, w in vec.items()}

    def _keys(self, subject: str, lang: str) -> list[tuple[str, str]]:
        """Группа записи; нет задач этого предмета — все предметы того же языка."""
        if self.sizes.get((subject, lang)):
            return [(subject, lang)]
        return [k for k in self.groups if k[1] == lang]

    def score(self, task: str, subject: str = "", language: str = "ru") -> float:
        """Максимальный косинус к задачам того же предмета и языка, 0..1."""
        q = self._weights(features(task))
        best = 0.0
        for key in self._keys(_subject(subject), _lang(language)):
            post = self.groups[key]
            acc: dict[int, float] = {}
            for g, w in q.items():
                for i, v in post.get(g, ()):
                    acc[i] = acc.get(i, 0.0) + w * v
            if acc:
                best = max(best, max(acc.values()))
        return min(1.0, best)


def enabled() -> bool:
    """TUTOR_UNFAMILIAR_FALLBACK=1 включает режим; по умолчанию выключен."""
    return os.getenv("TUTOR_UNFAMILIAR_FALLBACK", "").strip().lower() in ("1", "true", "yes", "on")


def threshold() -> float:
    try:
        return float(os.getenv("TUTOR_UNFAMILIAR_THRESHOLD") or UNFAMILIAR_THRESHOLD)
    except ValueError:
        return UNFAMILIAR_THRESHOLD


def build_index() -> FamiliarityIndex:
    """Индекс по TUTOR_FAMILIARITY_CSV или data/train.csv."""
    src = os.getenv("TUTOR_FAMILIARITY_CSV")
    return FamiliarityIndex(Path(src) if src else None)

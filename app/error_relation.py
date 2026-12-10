"""Связь ответа ученика с верным, посчитанная кодом: модели 0.8B трудно самой понять,
во сколько раз ответ отличается, сменился ли знак или взято число из условия.
Строка добавляется к сообщению с задачей при TUTOR_ANALYSIS=1; верный ответ в ней не повторяется."""
from __future__ import annotations

import re
from fractions import Fraction

from app.leak import _as_number

_NUM = re.compile(r"(?<![\w.,])-?\d+(?:[.,]\d+)?")


def _task_numbers(task: str) -> set[Fraction]:
    out = set()
    for m in _NUM.findall(task or ""):
        v = _as_number(m)
        if v is not None:
            out.add(v)
    return out


def _is_int(x: Fraction) -> bool:
    return x.denominator == 1


def relation(row: dict, right: bool) -> str:
    """Строка «Проверка: …» для сообщения модели."""
    if right:
        return "Проверка: ответ ученика верный."
    head = "Проверка: ответ ученика неверный."
    s, c = _as_number(str(row.get("student_answer") or "")), _as_number(str(row.get("correct_answer") or ""))
    if s is None or c is None or s == c:
        return head
    if s == -c:
        return head + " Отличается только знаком."
    if c != 0 and s != 0:
        r = s / c
        for k in (10, 100, 1000, 10000):
            if r == k:
                return head + f" Он в {k} раз больше верного: проверь единицы измерения или запятую."
            if r == Fraction(1, k):
                return head + f" Он в {k} раз меньше верного: проверь единицы измерения или запятую."
        if s * c == 1:
            return head + " Это обратная величина: перепутаны числитель и знаменатель."
        if _is_int(r) and 2 <= r <= 9:
            return head + f" Он ровно в {r} раза больше верного: лишний множитель."
        if _is_int(1 / r) and 2 <= 1 / r <= 9:
            return head + f" Он ровно в {1 / r} раза меньше верного: пропущен множитель."
    if s in _task_numbers(str(row.get("task") or "")):
        return head + " Ученик записал число из условия, а не результат."
    if c != 0 and abs(s / c - 1) < Fraction(3, 100):
        return head + " Ответ близок к верному: ошибка округления или промежуточного шага."
    return head + (" Ответ больше верного." if s > c else " Ответ меньше верного.")

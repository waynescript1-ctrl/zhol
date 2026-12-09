"""Сырые метрики модели: служебные счётчики Tutor.last_stats, агрегат бенча, отчёт, kk_parity.

Фейковые модели отдают утечку, английский текст, русский на kk-записи, обрезанный и битый JSON.
Главное условие: счётчики не меняют ответ по ТЗ ни на байт."""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

from app.tutor import Tutor, TutorAnswer, fallback_texts
from bench import report, run_bench

ROOT = Path(__file__).resolve().parent.parent

RU = {"id": "r1", "subject": "math", "language": "ru", "task": "Найди произведение 7 и 8.",
      "correct_answer": "56", "student_answer": "54"}
KK = {"id": "k1", "subject": "math", "language": "kk", "task": "7 мен 8 көбейтіндісін тап.",
      "correct_answer": "56", "student_answer": "54"}
RU_RIGHT = dict(RU, id="r2", student_answer="56")

GOOD_RU = {"diagnosis": "Ты ошибся в таблице умножения на семь.",
           "hint_steps": ["Сложи семь восемь раз подряд", "Сравни с тем, что получилось у тебя"],
           "check_question": "Сколько будет семь умножить на два?"}
GOOD_KK = {"diagnosis": "Сен жетіге көбейту кестесінде қателестің.",
           "hint_steps": ["Жетіні сегіз рет қатарынан қос", "Шыққанын өз жауабыңмен салыстыр"],
           "check_question": "Жетіні екіге көбейтсең, қанша болады?"}
LEAK_RU = {"diagnosis": "Правильный ответ 56, а у тебя 54.",
           "hint_steps": ["Получится 56", "Сложи семь восемь раз подряд"],
           "check_question": "Сколько будет семь умножить на два?"}
ENGLISH = {"diagnosis": "You made a mistake in the multiplication table.",
           "hint_steps": ["Check the multiplication again", "Count every step carefully"],
           "check_question": "What is seven times two?"}
TRUNCATED = '{"diagnosis": "Ты ошибся в таблице умножения на семь.", "hint_steps": ["Сложи семь восемь раз", "Сравн'


def dump(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


class Seq:
    """Фейковая модель: отдаёт заготовленные тексты по очереди (последний — дальше всегда)."""

    def __init__(self, *raws):
        self.raws, self.n = list(raws), 0

    def generate(self, row, fewshot, temperature=None):
        self.n += 1
        return self.raws[min(self.n, len(self.raws)) - 1]


def make(*raws) -> Tutor:
    t = Tutor(backend="rule", fewshot_k=0)
    if raws:
        t.backend = Seq(*raws)
    return t


def answer_bytes(t: Tutor, row: dict) -> bytes:
    ans, raw = t.answer(row)
    return json.dumps([ans.to_dict(), raw], ensure_ascii=False, sort_keys=True).encode("utf-8")


def check_rows() -> list[dict]:
    with (ROOT / "data" / "check.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ------------------------------------------------------------------ ответ по ТЗ не меняется

FAKES = {
    "rule": (),
    "good_ru": (dump(GOOD_RU),),
    "leak": (dump(LEAK_RU),),
    "english": (dump(ENGLISH),),
    "truncated": (TRUNCATED,),
    "garbage": ("not a json at all",),
    "russian_then_kk": (dump(GOOD_RU), dump(GOOD_KK)),
}


@pytest.mark.parametrize("name", sorted(FAKES))
def test_counters_do_not_change_answer_bytes(name):
    """С включёнными счётчиками и с выключенными (нет _tls) ответ и сырой текст побайтно те же."""
    rows = check_rows() + [RU, KK, RU_RIGHT]
    on, off = make(*FAKES[name]), make(*FAKES[name])
    off._tls = None  # путь без служебных счётчиков
    for row in rows:
        if FAKES[name]:
            on.backend.n = off.backend.n = 0  # каждая запись — с первого заготовленного текста
        assert answer_bytes(on, row) == answer_bytes(off, row), row["id"]
        assert on.last_stats is not None and off.last_stats is None


def test_response_has_only_tz_fields():
    t = make(dump(LEAK_RU))
    ans, _ = t.answer(RU)
    assert set(ans.to_dict()) == {"diagnosis", "hint_steps", "check_question"}
    assert isinstance(t.last_stats, dict)


# ------------------------------------------------------------------ счётчики на фейковых моделях

def test_good_model_needs_no_fixes():
    t = make(dump(GOOD_RU))
    t.answer(RU)
    s = t.last_stats
    assert s["raw_json_ok"] and not s["raw_json_repaired"]
    assert s["raw_leak_fields"] == 0 and s["masked_fields"] == 0
    assert s["replaced_fields"] == 0 and s["lang_fixed_fields"] == 0
    assert not s["lang_fail_raw"] and not s["retried"] and not s["lang_forced"]


def test_leak_counted_before_mask():
    t = make(dump(LEAK_RU))
    ans, _ = t.answer(RU)
    s = t.last_stats
    assert s["raw_json_ok"]
    assert s["raw_leak_fields"] == 2          # диагноз и шаг «Получится 56»
    assert s["masked_fields"] >= 2
    assert "56" not in ans.text()             # после проверок утечки нет
    assert s["replaced_fields"] >= 1          # обрубки заменены запасными текстами


def test_right_student_is_not_a_raw_leak_but_is_masked():
    t = make(dump(dict(GOOD_RU, diagnosis="Верно, получилось 56: таблица умножения применена правильно.")))
    t.answer(RU_RIGHT)
    s = t.last_stats
    assert s["raw_leak_fields"] == 0 and s["masked_fields"] >= 1


def test_english_answer_on_ru_row():
    be = Seq(dump(ENGLISH))
    t = make()
    t.backend = be
    ans, _ = t.answer(RU)
    s = t.last_stats
    assert s["raw_json_ok"] and s["lang_fail_raw"]
    assert s["retried"] and s["retry_reason"] == "language" and not s["used_retry"]
    assert s["lang_forced"] and s["lang_fixed_fields"] >= 3
    fb = fallback_texts("ru", False, "math")
    assert ans.diagnosis == fb["diagnosis"] and s["replaced_fields"] >= 3


def test_language_retry_used():
    t = make(dump(GOOD_RU), dump(GOOD_KK))
    ans, _ = t.answer(KK)
    s = t.last_stats
    assert s["lang_fail_raw"] and s["retried"] and s["used_retry"]
    assert not s["lang_forced"] and s["replaced_fields"] == 0
    assert ans.diagnosis == GOOD_KK["diagnosis"]


def test_truncated_json_is_repaired_not_raw_ok():
    t = make(TRUNCATED)
    t.answer(RU)
    s = t.last_stats
    assert not s["raw_json_ok"] and s["raw_json_repaired"]
    assert s["replaced_fields"] >= 1  # вопрос дополнен шаблоном


def test_garbage_is_full_fallback():
    t = make("not a json at all")
    ans, _ = t.answer(RU)
    s = t.last_stats
    assert not s["raw_json_ok"] and not s["raw_json_repaired"]
    assert not s["lang_fail_raw"]  # нечего проверять: формат сломан, это видно по raw_json_ok
    assert s["replaced_fields"] == 1 + len(ans.hint_steps) + 1


def test_rule_backend_counters():
    t = make()
    t.answer(RU_RIGHT)  # rule даёт один шаг: второй дополняется шаблоном
    s = t.last_stats
    assert not s["raw_json_ok"] and s["replaced_fields"] == 1 and not s["retried"]


# ------------------------------------------------------------------ бенч и отчёт

def _bench(tutor: Tutor, rows: list[dict]):
    def call(row):
        parsed, raw = tutor.answer(row)
        return parsed, raw, tutor.last_stats
    return run_bench.evaluate(rows, call)


def test_bench_aggregates_raw_by_language():
    rows = [RU, dict(RU, id="r3"), KK, dict(KK, id="k2")]
    t = make(dump(LEAK_RU))  # на kk-записях тот же русский текст: чужой язык
    metrics, results = _bench(t, rows)
    raw = metrics["raw"]
    assert raw["ru"]["records"] == 2 and raw["kk"]["records"] == 2 and raw["all"]["records"] == 4
    assert raw["ru"]["raw_leak"] == 1.0 and raw["ru"]["final_leak"] == 0.0
    assert raw["ru"]["raw_json_ok"] == 1.0 and raw["ru"]["masked"] == 1.0
    assert raw["kk"]["raw_lang_fail"] == 1.0 and raw["kk"]["lang_fixed"] == 1.0
    assert raw["kk"]["retried"] == 1.0 and raw["kk"]["final_lang_ok"] == 1.0
    assert all(isinstance(r["stats"], dict) for r in results)

    text = report.build(metrics, results, csv_path="x.csv", url=None, full=False)
    assert "## Модель до проверок / после проверок" in text
    section = text.split("## Модель до проверок / после проверок", 1)[1].split("\n## ", 1)[0]
    table = [ln for ln in section.splitlines() if ln.startswith(("| ru | 2 |", "| kk | 2 |", "| все | 4 |"))]
    assert len(table) == 3
    head = next(ln for ln in section.splitlines() if ln.startswith("| Язык | Записей | JSON нужной формы сам"))
    assert "Утечка в сыром ответе" in head and "Замена поля шаблоном" in head and "Исправление языка" in head
    assert head.count("|") == table[0].count("|")


def test_bench_without_stats_says_so():
    def call(row):  # как --url: сервис отдаёт только ответ по ТЗ
        return TutorAnswer("Своё.", ["Один", "Два"], "Почему?"), "x"
    metrics, results = run_bench.evaluate([RU, KK], call)
    assert metrics["raw"] is None
    text = report.build(metrics, results, csv_path="x.csv", url="http://x", full=False)
    assert "Служебных счётчиков нет" in text


def test_bench_results_json_has_stats(tmp_path, monkeypatch):
    csv_path = tmp_path / "c.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(RU))
        w.writeheader()
        w.writerows([RU, KK])
    out = tmp_path / "res.json"
    monkeypatch.setattr(report, "save", lambda text: (tmp_path / "BENCH_REPORT.md", tmp_path / "h.md"))
    monkeypatch.setenv("TUTOR_BACKEND", "rule")
    monkeypatch.setattr("sys.argv", ["run_bench", "--csv", str(csv_path), "--out", str(out)])
    run_bench.main()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert set(data["metrics"]["raw"]) >= {"ru", "kk", "all"}
    assert all(set(a["stats"]) >= {"raw_json_ok", "raw_leak_fields", "masked_fields", "replaced_fields",
                                   "retried", "lang_fixed_fields", "lang_fail_raw"} for a in data["answers"])


# ------------------------------------------------------------------ kk_parity

_spec = importlib.util.spec_from_file_location("kk_parity", ROOT / "scripts" / "kk_parity.py")
kp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kp)


def test_kk_parity_raw_columns():
    rows = {"r1": dict(RU, ref_diagnosis=""), "k1": dict(KK, ref_diagnosis="")}
    st = {"raw_json_ok": True, "raw_leak_fields": 1, "retried": False, "replaced_fields": 0,
          "lang_fixed_fields": 0}
    answers = [{"id": "r1", "answer": GOOD_RU, "leak": False, "latency": 1.0, "stats": st},
               {"id": "k1", "answer": GOOD_KK, "leak": False, "latency": 1.0,
                "stats": dict(st, raw_json_ok=False, raw_leak_fields=0, retried=True, lang_fixed_fields=2)}]
    res = kp.per_language(rows, answers)
    assert res["ru"]["raw_json"] == 1.0 and res["ru"]["raw_leak"] == 1.0
    assert res["kk"]["retried"] == 1.0 and res["kk"]["lang_fixed"] == 1.0 and res["kk"]["raw_json"] == 0.0
    assert res["kk-ru"]["raw_json"] == -1.0
    table = kp.format_table("v", res)
    assert "JSON сам" in table and "утечка до маски" in table and "-100.0 п.п." in table


def test_kk_parity_old_results_without_stats():
    rows = {"r1": dict(RU, ref_diagnosis="")}
    res = kp.per_language(rows, [{"id": "r1", "answer": GOOD_RU, "leak": False, "latency": 1.0}])
    assert res["ru"]["raw_json"] is None and res["ru"]["stats_n"] == 0
    assert "—" in kp.format_table("v", res)

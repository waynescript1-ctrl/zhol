"""Второй круг дистилляции: промпт v2, --audit-filter, --kk-max-len, --dry-run, gen_tasks --topics.
Промпт v1 и задачи первого круга не меняются. Модель не нужна: учитель — подставной объект."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

SYNTH = Path(__file__).resolve().parent.parent / "data" / "synth"
sys.path.insert(0, str(SYNTH))

import audit_synth as a  # noqa: E402
import gen_refs as g  # noqa: E402
import gen_tasks as gt  # noqa: E402

TRAIN = g.read_csv(g.TRAIN)
BY_ID = {r["id"]: r for r in TRAIN}
SUBJECTS = ("math", "physics", "chemistry", "informatics")
# примеры в prompts/teacher_v2_*.txt
V2_EXAMPLES = {"ru": ("504", "1231"), "kk": ("31", "11")}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------- v1 байт-в-байт как в первом круге ----------
# хеши сняты с gen_refs.py до добавления v2 (коммит 2b6aa17)
V1_SYSTEM_SHA = "7cb3f1080c6247af716c5b9c2f6927af0132e4f2662e2b35cac5df887513b0dc"
V1_USER_SHA = "397eee5fa90d4d46c7d59ea0836a6fda4a4aa979b779785a74966bc4d4353475"
ROW_KK = {"id": "1", "subject": "math", "level": "старшая школа", "topic": "t", "language": "kk",
          "task": "2+2?", "correct_answer": "4", "student_answer": "5", "is_correct": "false",
          "error_type": "calc"}
ROW_RU = {**ROW_KK, "language": "ru", "student_answer": "4", "is_correct": "true", "error_type": ""}


def test_v1_system_prompt_unchanged():
    sp = {f"{lang}.{s}": g.system_prompt(lang, s) for lang in ("ru", "kk") for s in SUBJECTS}
    assert _sha(json.dumps(sp, ensure_ascii=False, sort_keys=True)) == V1_SYSTEM_SHA
    assert all(g.system_prompt(lang, s, "v1") == g.system_prompt(lang, s)
               for lang in ("ru", "kk") for s in SUBJECTS)


def test_v1_user_message_unchanged():
    assert _sha(g.user_message(ROW_KK) + g.user_message(ROW_RU)) == V1_USER_SHA


def test_v1_messages_and_pool_unchanged():
    tasks = g.read_csv(g.SYNTH / "tasks_new_topics.csv")[:8]
    pool = g.FewShotPool(TRAIN)
    assert not pool.second
    for row in tasks:
        shots = pool.pick(row, 3)
        assert g.build_messages(row, shots) == g.build_messages(row, shots, "v1")
        assert g.build_messages(row, shots)[0]["content"] == g.system_prompt(row["language"], row["subject"])


def test_cli_defaults_are_round_one():
    args = g.build_parser().parse_args([])
    assert args.prompt == "v1" and not args.audit_filter and not args.dry_run and not args.kk_max_len


def test_unknown_prompt_version():
    with pytest.raises(ValueError):
        g.system_prompt("ru", "math", "v3")


# ---------- промпт v2 ----------

@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_v2_prompt_has_rules(lang):
    p = g.system_prompt(lang, "chemistry", "v2")
    assert "«химия»" in p and "{subject}" not in p and "{prefix}" not in p
    assert f"«{g.CORRECT_PREFIX[lang]}:»" in p          # верный ответ: кратко почему верно
    assert "= 30 г/моль" in p                           # шаг не считает сам
    assert "НИКОГДА" in p and "строго JSON" in p
    hedge = ("«немесе»", "«әлде»") if lang == "kk" else ("«или»", "«либо»")
    assert all(h in p for h in hedge)                   # диагноз без перечисления вариантов
    if lang == "kk":
        assert "«сен»" in p and "-ыңыз" in p and "школьная терминология РК" in p
        assert "сложный процент → күрделі пайыз" in p and "тепло → жылу" in p
        assert "220 символов" in p and "Смысл важнее краткости" in p
    else:
        assert "«ты»" in p and "«Найдите»" in p
        assert "220" not in p                           # краткость только для kk


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_v2_examples_are_clean_references(lang):
    """Примеры в промпте — дословно эталоны train.csv без дефектов audit_synth и фильтров."""
    p = g.system_prompt(lang, "math", "v2")
    bounds = g.length_bounds(TRAIN)
    ids = V2_EXAMPLES[lang]
    assert f"id {ids[0]} и {ids[1]}" in p
    flags = []
    for i in ids:
        r = BY_ID[i]
        assert r["language"] == lang
        assert g.reference_json(r) in p and r["task"] in p
        assert a.audit_row(r) == {}
        assert g.validate(g.row_obj(r), r, bounds) is None
        assert not g.yes_no_check(r)
        flags.append(r["is_correct"])
    assert flags == ["false", "true"]


def test_v2_kk_second_example_within_length_target():
    assert g.ref_len(BY_ID[V2_EXAMPLES["kk"][1]]) <= 220


def test_v2_pool_prefers_clean_examples():
    keep = g.v2_example_filter(TRAIN)
    pool = g.FewShotPool(TRAIN, keep)
    kk_max = g.kk_len_limit(TRAIN, "p75")
    for row in g.read_csv(g.SYNTH / "tasks_new_topics.csv")[:40]:
        shots = pool.pick(row, 3)
        assert len(shots) == 3
        clean = [r for r in pool.by_key[(row["language"], row["subject"])]
                 if id(r) not in pool.second and r["task"] != row["task"]]
        if len({r["ref_diagnosis"] for r in clean}) >= 3:
            for s in shots:
                assert a.audit_row(s) == {} and not g.yes_no_check(s)
                if s["language"] == "kk":
                    assert g.ref_len(s) <= kk_max


def test_yes_no_check():
    assert g.yes_no_check({"language": "ru", "ref_check": "Можно ли вычислить log₂ от −1?"})
    assert not g.yes_no_check({"language": "ru", "ref_check": "Чему равен lim tg(2x)/x?"})
    assert g.yes_no_check({"language": "kk", "ref_check": "Нақты кескін фокустан жақын бола ма?"})
    assert not g.yes_no_check({"language": "kk", "ref_check": "Көлемі қалай өзгереді?"})


# ---------- --audit-filter ----------

DETECTORS = g.audit_detectors(TRAIN)
KK_WRONG = BY_ID["31"]
RU_WRONG = BY_ID["504"]


def _with(row: dict, **ref) -> dict:
    return {**row, **ref}


def test_audit_detectors_calibrated():
    assert {"diag_hedge", "register", "step_computes", "kk_foreign"} <= set(DETECTORS)


def test_audit_filter_catches_defects():
    f = g.AuditFilter(DETECTORS)
    assert f(KK_WRONG) is None and f(RU_WRONG) is None
    hedge = _with(KK_WRONG, ref_diagnosis="Сен молярлық көлемді қате алдың немесе температураны ескермедің.")
    assert f(hedge).startswith("audit: diag_hedge")
    siz = _with(KK_WRONG, ref_hints="Температураны кельвинмен алыңыз | pV = nRT теңдеуін қолдан")
    assert f(siz).startswith("audit: register")
    computes = _with(RU_WRONG, ref_hints="Домножь и раздели дробь на 5x | Посчитай 5·1/9 = 0,56 и сравни")
    assert f(computes).startswith("audit: step_computes")
    foreign = _with(KK_WRONG, ref_hints="Сложный пайыз формуласын қолдан | Температураны кельвинмен ал")
    assert f(foreign).startswith("audit: kk_foreign")


def test_kk_len_limit():
    p75 = g.kk_len_limit(TRAIN, "p75")
    kk = sorted({(r["ref_diagnosis"], r["ref_hints"], r["ref_check"]): g.ref_len(r)
                 for r in TRAIN if r["language"] == "kk"}.values())
    assert sum(v <= p75 for v in kk) / len(kk) == pytest.approx(0.75, abs=0.02)
    assert g.kk_len_limit(TRAIN, "") == 0 and g.kk_len_limit(TRAIN, "0") == 0
    assert g.kk_len_limit(TRAIN, "300") == 300
    with pytest.raises(ValueError):
        g.kk_len_limit(TRAIN, "медиана")


def test_kk_long_only_for_kk():
    f = g.AuditFilter((), kk_max=100)
    assert f(KK_WRONG).startswith("audit: kk_long")
    assert f(RU_WRONG) is None                          # ru длину не режем
    assert g.AuditFilter((), 0)(KK_WRONG) is None


class FakeTeacher:
    """Подставной учитель: отдаёт ответы по очереди, запоминает сообщения."""

    def __init__(self, *answers: dict):
        self.answers, self.calls = list(answers), []

    def ask(self, messages, **kw):
        self.calls.append(messages)
        return json.dumps(self.answers[min(len(self.calls), len(self.answers)) - 1], ensure_ascii=False)


def _task(row: dict) -> dict:
    return {**row, "ref_diagnosis": "", "ref_hints": "", "ref_check": "", "task": row["task"] + " "}


def test_process_audit_filter_regenerates():
    good = g.row_obj(KK_WRONG)
    bad = {**good, "diagnosis": "Сен молярлық көлемді қате алдың немесе температураны ескермедің."}
    pool = g.FewShotPool(TRAIN, g.v2_example_filter(TRAIN))
    task = _task(KK_WRONG)
    # без фильтра дефектный ответ принимается (как в первом круге)
    ok, rec = g.process(task, FakeTeacher(bad, good), pool, 3, 3, prompt="v2")
    assert ok and "немесе" in rec["ref_diagnosis"]
    # с фильтром — отказ и перегенерация
    t = FakeTeacher(bad, good)
    ok, rec = g.process(task, t, pool, 3, 3, prompt="v2", audit=g.AuditFilter(DETECTORS))
    assert ok and rec["ref_diagnosis"] == good["diagnosis"] and len(t.calls) == 2
    assert "Краткость" in t.calls[0][0]["content"]       # ушёл промпт v2
    ok, rec = g.process(task, FakeTeacher(bad), pool, 2, 3, audit=g.AuditFilter(DETECTORS))
    assert ok is False and rec["reason"].startswith("audit: diag_hedge") and rec["attempts"] == 2


def test_finalize_audit_drops_defects():
    # другой эталон (иначе дедупликация подсказок уберёт копию раньше аудита)
    hedge = _with(BY_ID["88"], ref_diagnosis="Сен кері кодты жаздың немесе биттерді дұрыс инверсияламадың.")
    rows = [KK_WRONG, hedge]
    final, rep = g.finalize(rows, [], 2, g.length_bounds(TRAIN), do_balance=False)
    assert len(final) == 2
    final, rep = g.finalize(rows, [], 2, g.length_bounds(TRAIN), do_balance=False,
                            audit=g.AuditFilter(DETECTORS))
    assert [r["id"] for r in final] == ["31"] and rep["rejected_refilter"] == {"audit": 1}


# ---------- --dry-run ----------

def test_dry_run_prints_v2_prompt_without_files(tmp_path, capsys):
    out, rej = tmp_path / "out.csv", tmp_path / "rej.csv"
    code = g.main(["--prompt", "v2", "--dry-run", "--out", str(out), "--rejected", str(rej),
                   "--final", str(tmp_path / "f.csv"), "--report", str(tmp_path / "r.json"),
                   "--url", "http://127.0.0.1:9/none"])
    text = capsys.readouterr().out
    assert code == 0
    assert text.count("===== id ") == 2 and " ru " in text and " kk " in text
    assert g.system_prompt("ru", "math", "v2") in text and g.system_prompt("kk", "math", "v2") in text
    assert "Верный ответ (не писать!)" in text
    assert not any(tmp_path.iterdir())


# ---------- gen_tasks --topics ----------

def test_gen_tasks_default_unchanged(tmp_path):
    out = tmp_path / "tasks.csv"
    gt.main(["--out", str(out), "--exclude", str(out)])
    # git на Windows может выдать файл с CRLF; генератор пишет LF
    assert out.read_bytes() == gt.OUT.read_bytes().replace(b"\r\n", b"\n")


def test_gen_tasks_topics(tmp_path):
    out = tmp_path / "round2.csv"
    gt.main(["--topics", "c_molar_mass,закон Кулона,I_HUFFMAN", "--out", str(out),
             "--seed", "20261210", "--id-start", "60001"])
    with open(out, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert {r["topic"] for r in rows} == {"молярная масса вещества", "закон Кулона", "кодирование Хаффмана"}
    assert rows[0]["id"] == "60001" and len({r["id"] for r in rows}) == len(rows)
    with open(gt.OUT, encoding="utf-8") as f:
        old = {r["task"] for r in csv.DictReader(f)}
    assert not old & {r["task"] for r in rows}         # задачи первого круга не повторяются
    assert {r["language"] for r in rows} == {"ru", "kk"}


def test_gen_tasks_topics_file_and_unknown(tmp_path):
    lst = tmp_path / "weak.txt"
    lst.write_text("# слабые темы\np_coulomb\n", encoding="utf-8")
    assert [t[3].__name__ for t in gt.select_topics(f"@{lst}")] == ["p_coulomb"]
    with pytest.raises(SystemExit):
        gt.select_topics("нет такой темы")

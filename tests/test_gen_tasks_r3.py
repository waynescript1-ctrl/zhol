"""Третий круг генераторов задач (data/synth/gen_tasks_r3.py): воспроизводимость, ответы, kk, утечки."""

from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

import pytest

SYNTH = Path(__file__).resolve().parent.parent / "data" / "synth"
sys.path.insert(0, str(SYNTH))

import gen_tasks as g  # noqa: E402
import gen_tasks_r3 as r3  # noqa: E402
import kk_checks  # noqa: E402

TOPICS = g.TOPICS_R3
IDS = [t[3].__name__ for t in TOPICS]


def test_enough_generators_and_subjects():
    assert 40 <= len(TOPICS) <= 60
    subjects = {t[0] for t in TOPICS}
    assert subjects == {"math", "physics", "chemistry", "informatics"}
    assert len(set(IDS)) == len(IDS) and len({t[2] for t in TOPICS}) == len(TOPICS)


def test_topics_file_matches_registry():
    names = [x.strip() for x in (SYNTH / "topics_r3.txt").read_text(encoding="utf-8").splitlines()
             if x.strip() and not x.startswith("#")]
    assert names == IDS
    assert [t[3].__name__ for t in g.select_topics("@" + str(SYNTH / "topics_r3.txt"))] == IDS


@pytest.mark.parametrize("topic", TOPICS, ids=IDS)
def test_generator_reproducible_and_sound(topic):
    gen = topic[3]
    a = [gen(random.Random(7)) for _ in range(1)]
    assert a == [gen(random.Random(7)) for _ in range(1)]
    rng = random.Random(11)
    n_errors, without = [], 0
    for _ in range(120):
        t = gen(rng)
        assert t["ans"] and isinstance(t["ans"], str)
        assert t["ru"].strip() and t["kk"].strip()
        errs = {e: v for e, v in t["errors"].items() if v is not None and v != t["ans"]}
        without += not errs               # build() такие задачи пропускает и берёт новую
        assert all(v and isinstance(v, str) for v in errs.values())
        n_errors.append(len(errs))
        assert "дөңгелект" not in t["kk"]
        assert not kk_checks.check_fields([t["kk"]]), (t["kk"], kk_checks.check_fields([t["kk"]]))
    assert without <= 12                                # не больше 10 % задач без отличающегося ответа
    assert sum(n_errors) / len(n_errors) >= 1.8         # в среднем не меньше двух видов ошибок на задачу


def test_no_overlap_with_eval_topics():
    assert len(r3.protected_topics()) >= 70
    for _, _, topic, _ in TOPICS:
        assert not r3.leaks(topic), (topic, r3.leaks(topic))
    # проверяющая функция действительно ловит темы из проверочных наборов
    for skipped in r3.SKIPPED_CANDIDATES:
        assert r3.leaks(skipped), skipped
    for prot in r3.protected_topics():
        assert r3.leaks(prot)


def test_no_task_text_in_eval_sets():
    protected = r3.protected_task_texts()
    rng = random.Random(5)
    for _, _, _, gen in TOPICS:
        for _ in range(40):
            t = gen(rng)
            assert t["ru"] not in protected and t["kk"] not in protected


def test_build_rows(tmp_path):
    rows = g.build(TOPICS, per_topic=30, seed=20261210, id_start=80001,
                   exclude=g.read_tasks(g.OUT))
    assert len(rows) >= 600
    assert [r["id"] for r in rows] == list(range(80001, 80001 + len(rows)))
    assert sum(r["is_correct"] == "true" for r in rows) / len(rows) >= 0.25
    for r in rows:
        assert list(r) == g.COLUMNS
        assert r["task"] and r["correct_answer"] and r["student_answer"] and r["topic"]
        assert (r["is_correct"] == "true") == (r["student_answer"] == r["correct_answer"])
        assert (r["error_type"] == "") == (r["is_correct"] == "true")
        assert r["ref_diagnosis"] == r["ref_hints"] == r["ref_check"] == ""
        if r["is_correct"] == "false":
            assert r["student_answer"] != r["correct_answer"]
    assert {r["language"] for r in rows} == {"ru", "kk"}
    # те же аргументы -> те же строки
    assert rows == g.build(TOPICS, per_topic=30, seed=20261210, id_start=80001, exclude=g.read_tasks(g.OUT))


def test_committed_tasks_r3_reproducible():
    path = SYNTH / "tasks_r3.csv"
    with open(path, encoding="utf-8") as fh:
        got = list(csv.DictReader(fh))
    want = g.build(g.select_topics("@" + str(SYNTH / "topics_r3.txt")), per_topic=30, seed=20261210,
                   id_start=80001, exclude=g.read_tasks(g.OUT))
    assert [dict(r) for r in got] == [{k: str(v) for k, v in r.items()} for r in want]
    assert len(got) >= 600


def test_first_round_output_unchanged():
    # третий круг не входит в список по умолчанию: tasks_new_topics.csv воспроизводится прежним
    assert not set(IDS) & {t[3].__name__ for t in g.TOPICS}
    rows = g.build()
    with open(g.OUT, encoding="utf-8") as fh:
        want = list(csv.DictReader(fh))
    assert [{k: str(v) for k, v in r.items()} for r in rows] == [dict(r) for r in want]


def test_no_banned_words():
    banned = ("жюри", "хакатон", "балл", "конкурс")
    for p in (SYNTH / "gen_tasks_r3.py", SYNTH / "topics_r3.txt", SYNTH / "tasks_r3.csv"):
        text = p.read_text(encoding="utf-8").lower()
        assert not [w for w in banned if w in text], p


def test_balance_helper():
    assert r3.balance(["Al", "O₂"], ["Al₂O₃"]) == [4, 3, 2]
    assert r3.balance(["C₃H₈", "O₂"], ["CO₂", "H₂O"]) == [1, 5, 3, 4]

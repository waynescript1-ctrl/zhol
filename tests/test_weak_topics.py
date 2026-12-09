"""scripts/weak_topics.py: выбор слабых тем по позаписным оценкам и сопоставление с генератором."""

import csv
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import weak_topics as wt  # noqa: E402

GEN = [("p_coulomb", "physics", "закон Кулона"), ("p_ohm_full_circuit", "physics", "закон Ома для полной цепи"),
       ("p_archimedes", "physics", "сила Архимеда"), ("m_cone_volume", "math", "объём конуса"),
       ("c_molar_mass", "chemistry", "молярная масса вещества")]


def write_items(path: Path, recs: list[tuple]) -> Path:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "lang", "subject", "topic", "source", "score_a", "score_b"])
        for i, (lang, subject, topic, a, b) in enumerate(recs):
            w.writerow([f"{path.stem}{i}", lang, subject, topic, "s", "" if a is None else a, "" if b is None else b])
    return path


def item(lang, topic, a, b, subject="s"):
    return {"lang": lang, "subject": subject, "topic": topic, "score_a": a, "score_b": b}


def test_match_exact_similar_and_subject_fallback():
    assert wt.match_topic("physics", "Закон Кулона", GEN, set())[:2] == ("p_coulomb", "закон Кулона")
    fn, _, why = wt.match_topic("physics", "закон Ома для участка цепи", GEN, set())
    assert fn == "p_ohm_full_circuit" and "похожая" in why and "цепи" in why
    fn, _, why = wt.match_topic("physics", "мост Уитстона", GEN, {"p_coulomb"})
    assert fn == "p_ohm_full_circuit" and "только по предмету" in why
    assert wt.match_topic("biology", "клетка", GEN, set())[0] == ""


def test_best_side_and_kk_weight():
    side, st = wt.topic_stats([item("ru", "t", 80.0, 60.0), item("kk", "t", 20.0, 10.0)],
                              kk_weight=1.5, threshold=50, prior=0)
    assert side == "a"
    assert st[0]["raw_mean"] == (80 + 1.5 * 20) / 2.5 and st[0]["low"] == 1 and st[0]["low_w"] == 1.5


def test_kk_weight_changes_ranking():
    items = [item("ru", "ru_weak", 0.0, 30.0), item("ru", "ru_weak", 0.0, 70.0),
             item("ru", "kk_weak", 0.0, 80.0), item("kk", "kk_weak", 0.0, 25.0)]
    _, st = wt.topic_stats(items, kk_weight=1.0, prior=0)
    assert wt.rank(st, "mean")[0]["topic"] == "ru_weak"  # 50 против 52.5
    _, st = wt.topic_stats(items, kk_weight=1.5, prior=0)
    assert wt.rank(st, "mean")[0]["topic"] == "kk_weak"  # 47 против 50


def test_prior_shrinks_small_topics():
    items = [item("ru", "big", 0.0, 40.0)] * 40 + [item("ru", "small", 0.0, 30.0)] + \
            [item("ru", "ok", 0.0, 90.0)] * 40
    _, st = wt.topic_stats(items, prior=0)
    assert wt.rank(st, "mean")[0]["topic"] == "small"
    _, st = wt.topic_stats(items, prior=3)
    assert wt.rank(st, "mean")[0]["topic"] == "big"
    assert wt.rank(st, "low")[0]["topic"] == "big"


def test_cli_latest_pair_writes_topics(tmp_path, capsys):
    rep = tmp_path / "rubric"
    rep.mkdir()
    old = write_items(rep / "2026-12-09_F0_vs_F1_items.csv", [("ru", "math", "объём конуса", 0, 0)] * 3)
    os.utime(old, (1, 1))
    recs = ([("ru", "physics", "закон Кулона", 40, 90)] * 4
            + [("kk", "physics", "закон Ома для участка цепи", 30, 35)] * 4
            + [("ru", "physics", "мост Уитстона", 20, 40)] * 4
            + [("kk", "chemistry", "молярная масса вещества", 80, 95)] * 4
            + [("ru", "math", "объём конуса", 50, None)] * 2)
    write_items(rep / "2026-12-10_F1_vs_F2_main_items.csv", recs)
    write_items(rep / "2026-12-10_F1_vs_F2_ho40_items.csv", [("kk", "math", "объём конуса", 10, 20)] * 4)
    gen_py = tmp_path / "gen_tasks.py"
    gen_py.write_text("def p_coulomb(r): pass\ndef p_ohm_full_circuit(r): pass\ndef p_archimedes(r): pass\n"
                      "def m_cone_volume(r): pass\ndef c_molar_mass(r): pass\n"
                      f"TOPICS = [{', '.join(f'({s!r}, 0, {t!r}, {fn})' for fn, s, t in GEN)}]\n",
                      encoding="utf-8")
    out = tmp_path / "weak.txt"
    assert wt.main(["--reports", str(rep), "-n", "3", "--gen-tasks", str(gen_py), "--out", str(out),
                    "--prior", "0"]) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    names = [x for x in lines if x and not x.startswith("#")]
    # последняя пара — F1 vs F2 (оба файла: main и ho40), лучшая версия F2
    assert "F2 (B)" in lines[1] and "ho40" in lines[0] and "main" in lines[0] and "F0" not in lines[0]
    # мост Уитстона: похожих названий нет -> первая не взятая тема физики
    assert names == ["m_cone_volume", "p_ohm_full_circuit", "p_coulomb"]
    text = "\n".join(lines)
    assert "только по предмету" in text and "мост Уитстона" in text and "c_molar_mass" not in names
    assert "->" in capsys.readouterr().out


def test_output_accepted_by_gen_tasks(tmp_path):
    """Файл читается настоящим select_topics генератора."""
    spec = importlib.util.spec_from_file_location("gt", wt.GEN_TASKS)
    gt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gt)
    rep = tmp_path / "r"
    rep.mkdir()
    write_items(rep / "2026-12-10_F1_vs_F2_items.csv",
                [("kk", "physics", "закон Ома для участка цепи", 10, 20), ("ru", "math", "формула Байеса", 5, 5),
                 ("ru", "biology", "клетка", 0, 0), ("kk", "chemistry", "pH слабой кислоты", 30, 30)])
    out = tmp_path / "w.txt"
    wt.main(["--reports", str(rep), "--out", str(out)])
    chosen = gt.select_topics("@" + str(out))
    assert {t[3].__name__ for t in chosen} == {"p_ohm_full_circuit", "m_compound_interest", "c_base_ph"}

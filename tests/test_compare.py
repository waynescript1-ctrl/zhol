"""scripts/compare.py: логика таблицы на подставных результатах (без моделей и сети)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import compare as cmp  # noqa: E402


def rec(latency, json_ok=True, leak=False, lang_ok=True):
    return {"latency": latency, "json_ok": json_ok, "leak": leak, "lang_ok": lang_ok}


def test_summarize_percentages_and_latency():
    res = [rec(1.0), rec(2.0), rec(3.0, leak=True), rec(4.0, json_ok=False, lang_ok=False)]
    row = cmp.summarize("m", res, [10, 20, 30, 40], size_mb=500)
    assert row["json_ok"] == 75.0 and row["leak"] == 25.0 and row["lang_ok"] == 75.0
    assert row["mean_s"] == pytest.approx(2.5)
    assert row["p95_s"] == 4.0
    assert row["size_mb"] == 500


def test_tps_median_only_over_passed_records():
    # прошли проверки: 1-я (10 ток / 1 с = 10) и 2-я (20 / 2 = 10); у 3-й утечка, у 4-й сломан JSON
    res = [rec(1.0), rec(2.0), rec(0.1, leak=True), rec(0.1, json_ok=False)]
    row = cmp.summarize("m", res, [10, 20, 1000, 1000])
    assert row["tps"] == pytest.approx(10.0)


def test_tps_none_without_tokens_or_passed():
    assert cmp.summarize("m", [rec(1.0)], None)["tps"] is None
    assert cmp.summarize("m", [rec(1.0, leak=True)], [5])["tps"] is None
    assert cmp.summarize("m", [rec(1.0)], [None])["tps"] is None


def test_summarize_empty():
    row = cmp.summarize("m", [], [])
    assert row["records"] == 0 and row["json_ok"] is None


def test_table_marks_best_and_dashes():
    rows = [cmp.summarize("ours", [rec(1.0), rec(1.0)], [20, 20], 400),
            cmp.summarize("other", [rec(2.0), rec(2.0, leak=True)], None, 800)]
    lines = cmp.render_table(rows).splitlines()
    assert lines[0].startswith("| Модель |") and "Ток/с" in lines[0]
    ours = next(x for x in lines if x.startswith("| ours"))
    other = next(x for x in lines if x.startswith("| other"))
    assert "0.0 *" in ours            # утечек меньше всего
    assert "1.00 *" in ours and "2.00" in other and "2.00 *" not in other
    assert "20.00" in ours and "—" in other     # у чужой скорости нет токенов
    assert "400 *" in ours and "800" in other and "800 *" not in other


def test_table_single_row_has_no_stars():
    row = cmp.render_table([cmp.summarize("x", [rec(1.0)], [10], 100)]).splitlines()[2]
    assert row.startswith("| x |") and "*" not in row


def test_parse_other_names_and_paths(tmp_path):
    f = tmp_path / "foo bar.gguf"
    f.write_bytes(b"x")
    got = cmp.parse_other(["a=" + str(f), str(f), "reg.io:5000/team/img:1", "img=reg.io/x:2", "a=/z.gguf"])
    assert got[0] == ("a", str(f))
    assert got[1] == ("foo bar", str(f))
    assert got[2] == ("img:1", "reg.io:5000/team/img:1")
    assert got[3] == ("img", "reg.io/x:2")
    assert got[4] == ("a#2", "/z.gguf")


def test_parse_other_windows_path_without_name():
    assert cmp.parse_other([r"C:\models\other.gguf"]) == [("other", r"C:\models\other.gguf")]


def test_looks_like_file():
    assert cmp.looks_like_file("nope.GGUF")
    assert not cmp.looks_like_file("registry/team:latest")


def test_llama_args_match_shared_script():
    text = " ".join(cmp.llama_args(4, 8081))
    sh = (ROOT / "scripts" / "llama_server_args.sh").read_text(encoding="utf-8")
    assert "-t 4" in text and "-c 2048" in text and "-np 1" in text and "--cache-ram 256" in text
    assert "-c ${LLAMA_CTX:-2048}" in sh and "-np ${LLAMA_PARALLEL:-1}" in sh
    assert "LLAMA_CACHE_RAM:-256" in sh


def test_percentile():
    assert cmp.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.95) == 10
    assert cmp.percentile([5], 0.95) == 5


def test_missing_model_exit_code(tmp_path):
    csv_path = tmp_path / "c.csv"
    csv_path.write_text("id,subject,language,task,correct_answer,student_answer\n"
                        "1,math,ru,2+2,4,5\n", encoding="utf-8")
    code = cmp.main(["--ours", str(tmp_path / "none.gguf"), "--csv", str(csv_path),
                     "--llama-server", "definitely-not-here"])
    assert code == 2

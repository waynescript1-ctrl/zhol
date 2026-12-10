"""Публичный прогон Kaggle-ноутбука: код из GitHub по COMMIT, синтетика обязательна, сверка sha256 и метрик;
scripts/kaggle_prepare.py подставляет параметры и проверяет ноутбук."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "data" / "synth"))

import kaggle_prepare as kp  # noqa: E402

NB_PATH = ROOT / "kaggle" / "train.ipynb"
META_PATH = ROOT / "kaggle" / "kernel-metadata.json"
NB = json.loads(NB_PATH.read_text(encoding="utf-8"))
CELLS = ["".join(c["source"]) for c in NB["cells"]]
CODE = "\n".join(s for s, c in zip(CELLS, NB["cells"]) if c["cell_type"] == "code")
MD = "\n".join(s for s, c in zip(CELLS, NB["cells"]) if c["cell_type"] == "markdown")
ALL = "\n".join(CELLS)


def test_nbformat_valid():
    nbformat = pytest.importorskip("nbformat")
    nbformat.validate(nbformat.from_dict(NB))
    kp.validate_nb(json.loads(NB_PATH.read_text(encoding="utf-8")))


def test_param_cell_first_and_defaults():
    assert NB["cells"][kp.PARAM_CELL]["cell_type"] == "code"
    assert kp.get_param(NB, "REPO_URL") == "https://github.com/waynescript1-ctrl/zhol"
    # пусто (подставляет kaggle_prepare.py) или закреплённый полный sha коммита
    assert re.fullmatch(r"|[0-9a-f]{40}", kp.get_param(NB, "COMMIT"))
    assert kp.get_param(NB, "SYNTH_SOURCE") in ("repo", "dataset")
    assert kp.get_param(NB, "SYNTH_SHARE") == 0.3
    # пусто или закреплённые метрики бенча (числа)
    em = kp.get_param(NB, "EXPECTED_METRICS")
    assert isinstance(em, dict) and all(isinstance(v, (int, float)) for v in em.values())


def _commit_check(commit: str):
    src = CELLS[2]
    block = src[src.index("if not re.fullmatch"):src.index("COMMIT = COMMIT.strip")]
    exec(block, {"re": re, "COMMIT": commit})


def test_empty_commit_is_clear_error():
    with pytest.raises(ValueError, match="укажи SHA релиза"):
        _commit_check("")
    with pytest.raises(ValueError):
        _commit_check("6b2605e")                     # короткий sha не принимается
    _commit_check("6b2605e4bd4a381a4313e5b2994932fdc72e4a7b")


def test_code_from_github_with_dataset_fallback_checked():
    assert "REPO_URL" in CELLS[2] and "'fetch'" in CELLS[2] and "--detach" in CELLS[2]
    assert "GIT_TERMINAL_PROMPT" in CELLS[2]
    # запасной путь: sha из файла в датасете печатается и сравнивается с COMMIT
    assert "sha в датасете" in CELLS[2] and "if sha != COMMIT" in CELLS[2]
    assert "if SHA != COMMIT" in CELLS[2]


def test_synth_missing_is_error_not_silent():
    assert "raise FileNotFoundError" in CELLS[2] and "SYNTH_SHARE > 0" in CELLS[2]
    assert "--require-synth" in CODE
    assert "_st.get('synth') != 'used'" in CODE
    assert "только на data/train.csv" not in CELLS[2].split("else:\n    SYNTH_SHA256")[0].split("if SYNTH_SHARE > 0")[1]


def test_final_sha_and_equivalence():
    last = CELLS[-1]
    assert "MODEL_SHA256 = file_sha256(path)" in last and "EXPECTED_SHA256" in last
    assert "EXPECTED_METRICS" in last and "METRIC_TOL" in last
    assert "EXPECTED_TRAIN_SHA256" in CODE
    assert "не гарантировано" in MD and "критерий эквивалентности" in MD


@pytest.mark.parametrize("pat", [
    r"yako64/zhol-src", r"(?i)scratchpad", r"(?i)worktree", r"[A-Za-z]:\\", r"(?i)/users/", r"(?i)appdata",
    r"PREP_QA", r"STATUS\.md", r"ghp_[A-Za-z0-9]{20,}", r"github_pat_", r"hf_[A-Za-z0-9]{20,}",
    r"KAGGLE_KEY", r"kaggle\.json", r"(?i)token\s*=\s*['\"][^'\"]{8,}",
])
def test_no_private_paths_or_tokens(pat):
    assert not re.search(pat, ALL), pat
    assert not re.search(pat, META_PATH.read_text(encoding="utf-8")), pat


def test_metadata_has_no_private_code_dataset():
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert "yako64/zhol-src" not in meta["dataset_sources"]
    assert meta["enable_internet"] and meta["enable_gpu"] and meta["code_file"] == "train.ipynb"


# ---- scripts/kaggle_prepare.py ----

SHA = "6b2605e4bd4a381a4313e5b2994932fdc72e4a7b"


def test_set_params_roundtrip_keeps_comments():
    nb = json.loads(NB_PATH.read_text(encoding="utf-8"))
    kp.set_params(nb, {"COMMIT": SHA, "EXPECTED_SHA256": "a" * 64, "EXPECTED_METRICS": {"json_ok": 1.0}})
    assert kp.get_param(nb, "COMMIT") == SHA
    assert kp.get_param(nb, "EXPECTED_SHA256") == "a" * 64
    assert kp.get_param(nb, "EXPECTED_METRICS") == {"json_ok": 1.0}
    assert re.search(rf"(?m)^COMMIT = '{SHA}'\s+# ", kp.param_source(nb))
    with pytest.raises(SystemExit):
        kp.set_params(nb, {"NO_SUCH_PARAM": 1})


def _copies(tmp_path):
    nb, meta = tmp_path / "train.ipynb", tmp_path / "kernel-metadata.json"
    nb.write_text(NB_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    meta.write_text(META_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    return nb, meta


def test_prepare_fails_without_synth_in_commit(tmp_path, monkeypatch):
    pytest.importorskip("nbformat")
    nb, meta = _copies(tmp_path)
    before = nb.read_bytes()
    monkeypatch.setattr(kp, "resolve_commit", lambda ref: SHA)
    monkeypatch.setattr(kp, "git", lambda *a, **k: "")
    monkeypatch.setattr(kp, "blob_in_commit", lambda sha, path: None)
    with pytest.raises(SystemExit, match="synth_final.csv нет в коммите"):
        kp.main(["--notebook", str(nb), "--metadata", str(meta), "--synth-source", "repo"])
    assert nb.read_bytes() == before   # ноутбук не тронут


def test_prepare_writes_params(tmp_path, monkeypatch, capsys):
    pytest.importorskip("nbformat")
    nb, meta = _copies(tmp_path)
    synth = b"id,task\n1,x\n"
    monkeypatch.setattr(kp, "resolve_commit", lambda ref: SHA)
    monkeypatch.setattr(kp, "git", lambda *a, **k: "")
    monkeypatch.setattr(kp, "blob_in_commit", lambda sha, path: synth)
    monkeypatch.setattr(kp, "train_sha_at", lambda *a: "b" * 64)
    bench = tmp_path / "bench_results.json"
    bench.write_text(json.dumps({"metrics": {"records": 100, "json_ok": 0.99, "leak": 0.0, "lang_ok": 0.98,
                                             "fallback": 0.01, "latency_avg_s": 4.1}}), encoding="utf-8")
    assert kp.main(["--notebook", str(nb), "--metadata", str(meta), "--synth-source", "repo",
                    "--expected-sha256", "C" * 64, "--bench-json", str(bench)]) == 0
    out = kp.load_nb(nb)
    assert kp.get_param(out, "COMMIT") == SHA
    assert kp.get_param(out, "EXPECTED_SHA256") == "c" * 64
    assert kp.get_param(out, "EXPECTED_TRAIN_SHA256") == "b" * 64
    assert kp.get_param(out, "EXPECTED_SYNTH_SHA256") == kp.sha256_bytes(synth)
    assert kp.get_param(out, "EXPECTED_METRICS") == {"json_ok": 0.99, "leak": 0.0, "lang_ok": 0.98, "fallback": 0.01}
    kp.validate_nb(out)
    assert json.loads(meta.read_text(encoding="utf-8"))["dataset_sources"] == []
    printed = capsys.readouterr().out
    assert "kaggle kernels push -p kaggle" in printed and "kaggle kernels output" in printed


def test_prepare_rejects_bad_sha256(tmp_path, monkeypatch):
    pytest.importorskip("nbformat")
    nb, meta = _copies(tmp_path)
    monkeypatch.setattr(kp, "resolve_commit", lambda ref: SHA)
    monkeypatch.setattr(kp, "git", lambda *a, **k: "")
    monkeypatch.setattr(kp, "blob_in_commit", lambda sha, path: b"x")
    with pytest.raises(SystemExit, match="sha256"):
        kp.main(["--notebook", str(nb), "--metadata", str(meta), "--no-train-sha", "--expected-sha256", "abc"])


def test_train_sha_at_real_commit_matches_recipe(tmp_path):
    """merge в выгрузке коммита (git archive) — то же, что шаг ноутбука; результат детерминирован."""
    import gen_refs as g
    synth = tmp_path / "synth.csv"
    train = g.read_csv(g.TRAIN)
    g.write_csv(synth, [{**r, "id": f"s{i}", "task": "синт " + r["task"]} for i, r in enumerate(train[:40])],
                g.COLUMNS)
    try:
        sha = kp.resolve_commit("HEAD")
    except SystemExit:
        pytest.skip("нет git")
    a = kp.train_sha_at(sha, "data/synth/synth_final.csv", 0.01, synth)
    b = kp.train_sha_at(sha, "data/synth/synth_final.csv", 0.01, synth)
    assert re.fullmatch(r"[0-9a-f]{64}", a) and a == b

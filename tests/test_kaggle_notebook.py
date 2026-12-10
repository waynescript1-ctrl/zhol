"""Kaggle-ноутбук и единый рецепт: ноутбук валиден, параметры на месте, вызывается scripts/final_recipe.py,
в нём нет ключей и токенов; сам рецепт собирает детерминированный train-файл."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "data" / "synth"))

import final_recipe as fr  # noqa: E402
import gen_refs as g  # noqa: E402

NB_PATH = ROOT / "kaggle" / "train.ipynb"
NB = json.loads(NB_PATH.read_text(encoding="utf-8"))
CODE = "\n".join("".join(c["source"]) for c in NB["cells"] if c["cell_type"] == "code")
ALL = "\n".join("".join(c["source"]) for c in NB["cells"])


def test_notebook_is_valid_nbformat():
    assert NB["nbformat"] == 4
    assert all("source" in c and c["cell_type"] in ("code", "markdown") for c in NB["cells"])
    code = re.sub(r"(?m)^(\s*)!.*$", r"\1pass", CODE)  # магии оболочки заменяем на pass
    compile(code, "train.ipynb", "exec")


@pytest.mark.parametrize("name,value", [
    ("REPO_URL", "'https://github.com/waynescript1-ctrl/zhol'"), ("COMMIT", None), ("EXPECTED_SHA256", None),
    ("EXPECTED_TRAIN_SHA256", None), ("EXPECTED_METRICS", None), ("CODE_DATASET", None),
    ("SYNTH_SHARE", "0.3"), ("SYNTH_CSV", "'data/synth/synth_final.csv'"), ("SYNTH_SOURCE", "'repo'"),
    ("SMOKE", "False"),
])
def test_parameters_present(name, value):
    m = re.search(rf"(?m)^{name}\s*=\s*(.+?)(\s+#.*)?$", CODE)
    assert m, f"нет параметра {name}"
    if value:
        assert m.group(1).strip() == value


def test_defaults_match_recipe():
    assert fr.RECIPE["synth_share"] == 0.3
    assert fr.RECIPE["synth_csv"] == "data/synth/synth_final.csv"
    assert fr.RECIPE["targets"] == "q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj"
    assert (fr.RECIPE["epochs"], fr.RECIPE["bs"], fr.RECIPE["grad_accum"]) == (1, 2, 8)
    assert fr.RECIPE["ref_share"] == 0.7   # v1.2: эталон группы в сообщении задачи


def test_notebook_calls_single_recipe_script():
    for step in ("merge", "train", "gguf"):
        assert f"{{RECIPE}} {step}" in CODE, step
    assert "scripts/final_recipe.py" in CODE and "report" in CODE
    # обучение и сборка идут только через единый скрипт, рецепт в ноутбуке не дублируется
    assert "train/train_lora.py" not in CODE
    assert "scripts/build_gguf.py" not in CODE
    assert "merge_train.py" not in CODE
    assert not re.search(r"(?m)^(TARGETS|EPOCHS|LR|RANK|BS|GRAD_ACCUM|EXTRA_CSV)\s*=", CODE)
    assert "SYNTH_SHARE" in CODE and "SYNTH_CSV" in CODE


def test_github_source_and_commit_pinned():
    assert "'fetch'" in CODE and "'checkout'" in CODE and "REPO_URL" in CODE
    assert "SOURCE_COMMIT.txt" in CODE and "'COMMIT'" in CODE and "'VERSION'" in CODE
    assert "укажи SHA релиза" in CODE   # пустой COMMIT — понятная ошибка


def test_no_secrets_or_forbidden_words():
    for pat in (r"kaggle\.json", r"KAGGLE_KEY", r"ghp_[A-Za-z0-9]{20,}", r"hf_[A-Za-z0-9]{20,}",
                r"(?i)api[_-]?key\s*[:=]\s*['\"][^'\"]{8,}", r"(?i)token\s*=\s*['\"][^'\"]{8,}"):
        assert not re.search(pat, ALL), pat
    words = ["жюр" + "и", "хака" + "тон", "бал" + "лы", "кон" + "курс"]
    assert not re.search("(?i)" + "|".join(words), ALL)


def test_kernel_metadata_matches_notebook():
    meta = json.loads((ROOT / "kaggle" / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert meta["code_file"] == "train.ipynb" and meta["enable_internet"] and meta["enable_gpu"]


def test_makefile_target():
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"(?m)^\.PHONY:.*\bfinal-recipe\b", mk)
    assert re.search(r"(?m)^final-recipe:", mk) and "scripts/final_recipe.py" in mk


# ---- сам рецепт ----

def _fake_synth(path: Path, n: int = 40) -> None:
    train = g.read_csv(g.TRAIN)
    rows = [{**r, "id": f"s{i}", "task": "синт " + r["task"]} for i, r in enumerate(train[:n])]
    g.write_csv(path, rows, g.COLUMNS)


def test_recipe_dry_run_prints_commands(tmp_path, capsys):
    assert fr.main(["all", "--work", str(tmp_path), "--llama-cpp", "lc", "--bin", "lb", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "train/train_lora.py" in out and "scripts/build_gguf.py" in out
    assert "--targets q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj" in out
    assert "--types q4_0,q8_0" in out


def test_recipe_without_synth_says_so(tmp_path, capsys):
    missing = str(tmp_path / "нет.csv")
    fr.main(["merge", "--work", str(tmp_path), "--synth-csv", missing])
    assert "ТОЛЬКО" in capsys.readouterr().out
    st = json.loads((tmp_path / "final_recipe.json").read_text(encoding="utf-8"))
    assert st["synth"] == "absent" and st["train_sha256"] == fr.sha256(g.TRAIN)
    with pytest.raises(SystemExit):
        fr.main(["merge", "--work", str(tmp_path), "--synth-csv", missing, "--require-synth"])


def test_recipe_merge_is_deterministic(tmp_path):
    synth = tmp_path / "synth.csv"
    _fake_synth(synth)
    shas = []
    for k in range(2):
        w = tmp_path / f"w{k}"
        fr.main(["merge", "--work", str(w), "--synth-csv", str(synth), "--synth-share", "0.01"])
        st = json.loads((w / "final_recipe.json").read_text(encoding="utf-8"))
        assert st["synth"] == "used"
        shas.append(st["train_sha256"])
    assert shas[0] == shas[1] != fr.sha256(g.TRAIN)

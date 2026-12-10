"""Срез словаря в конвейере final_recipe -> build_gguf: build_gguf --trim-vocab после квантования вызывает
scripts/trim_vocab.py так же, как `make trim-vocab`, и кладёт результат в model.gguf; final_recipe включает срез
по умолчанию и печатает sha256 обоих файлов; Kaggle-ноутбук делает срез в ячейке сборки и бенчит урезанную модель.
Без модели и llama.cpp: команды подменяются."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_gguf as bg  # noqa: E402
import final_recipe as fr  # noqa: E402

NB = json.loads((ROOT / "kaggle" / "train.ipynb").read_text(encoding="utf-8"))
CELLS = ["".join(c["source"]) for c in NB["cells"]]
CODE = "\n".join(s for s, c in zip(CELLS, NB["cells"]) if c["cell_type"] == "code")


# ---- build_gguf ----

def _layout(tmp_path: Path) -> tuple[Path, Path, Path]:
    merged = tmp_path / "merged"
    merged.mkdir()
    (merged / "config.json").write_text("{}", encoding="utf-8")
    (merged / "model.safetensors").write_bytes(b"w")
    lc = tmp_path / "llama.cpp"
    (lc / "gguf-py" / "gguf").mkdir(parents=True)
    (lc / "convert_hf_to_gguf.py").write_text("", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("llama-imatrix", "llama-quantize"):
        (bin_dir / name).write_text("", encoding="utf-8")
    return merged, lc, bin_dir


def _fake_run(calls: list):
    def run(cmd, env=None):
        cmd = [str(c) for c in cmd]
        calls.append(cmd)
        if cmd[0].endswith("llama-quantize"):
            Path(cmd[-3]).write_bytes(b"q" * 100)          # ... f16 dst TYPE threads
        elif "--outfile" in cmd:
            Path(cmd[cmd.index("--outfile") + 1]).write_bytes(b"f16")
        elif any(c.endswith("trim_vocab.py") for c in cmd):
            out = Path(cmd[cmd.index("--out") + 1])
            out.write_bytes(b"t" * 60)
            Path(cmd[cmd.index("--report") + 1]).write_text(
                json.dumps({"tokens_before": 248320, "tokens_after": 58352}), encoding="utf-8")
    return run


def _main(monkeypatch, argv: list[str], calls: list) -> None:
    monkeypatch.setattr(bg, "run", _fake_run(calls))
    monkeypatch.setattr(bg, "write_calib", lambda *a, **k: {"rows": 0})
    monkeypatch.setattr(sys, "argv", ["build_gguf.py", *argv])
    bg.main()


def test_build_gguf_trims_after_quantize(tmp_path, monkeypatch):
    merged, lc, bin_dir = _layout(tmp_path)
    out = tmp_path / "out"
    calls: list = []
    _main(monkeypatch, [str(merged), "--out", str(out), "--llama-cpp", str(lc), "--bin", str(bin_dir),
                        "--types", "q4_0,q8_0", "--trim-vocab"], calls)
    trim = calls[-1]
    assert trim[1].endswith("trim_vocab.py"), "срез — последний шаг после квантования"
    assert [c for c in calls if c[0].endswith("llama-quantize")], "квантование было до среза"
    assert Path(trim[trim.index("--model") + 1]) == out / "model-q4_0.gguf"
    assert Path(trim[trim.index("--out") + 1]) == out / "model.gguf"
    assert Path(trim[trim.index("--gguf-py") + 1]) == (lc / "gguf-py").resolve()
    assert "--hf-name" not in trim and "--texts" not in trim and "--no-reserve" not in trim  # как make trim-vocab
    man = json.loads((out / "build_gguf.json").read_text(encoding="utf-8"))
    assert man["trim_vocab"] is True
    assert man["files"]["model.gguf"]["trimmed_from"] == "model-q4_0.gguf"
    assert man["files"]["model.gguf"]["tokens"] == 58352
    assert man["files"]["model.gguf"]["sha256"] == bg.sha256(out / "model.gguf")
    assert man["files"]["model-q4_0.gguf"]["type"] == "Q4_0"   # полный Q4_0 остаётся рядом


def test_build_gguf_without_flag_does_not_trim(tmp_path, monkeypatch):
    merged, lc, bin_dir = _layout(tmp_path)
    calls: list = []
    _main(monkeypatch, [str(merged), "--out", str(tmp_path / "out"), "--llama-cpp", str(lc), "--bin", str(bin_dir),
                        "--types", "q4_0"], calls)
    assert not any(c[1].endswith("trim_vocab.py") for c in calls if len(c) > 1)
    assert not (tmp_path / "out" / "model.gguf").exists()


@pytest.mark.parametrize("types,drop_gguf_py", [("q8_0", False), ("q4_0", True)])
def test_build_gguf_trim_fails_early(tmp_path, monkeypatch, types, drop_gguf_py):
    merged, lc, bin_dir = _layout(tmp_path)
    if drop_gguf_py:
        (lc / "gguf-py" / "gguf").rmdir()
    calls: list = []
    with pytest.raises(SystemExit):
        _main(monkeypatch, [str(merged), "--out", str(tmp_path / "out"), "--llama-cpp", str(lc),
                            "--bin", str(bin_dir), "--types", types, "--trim-vocab"], calls)
    assert calls == [], "ошибка до долгой сборки"


def test_trim_cmd_is_make_trim_vocab():
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    rule = re.search(r"(?m)^trim-vocab:.*\n\t(.+)$", mk).group(1)
    assert "scripts/trim_vocab.py --model $(MODEL) --out $(OUT)" in rule and "--gguf-py" in rule
    cmd = [str(c) for c in bg.trim_cmd(Path("a.gguf"), Path("b.gguf"), Path("gp"), Path("r.json"))]
    assert cmd[1:] == [str(ROOT / "scripts" / "trim_vocab.py"), "--model", "a.gguf", "--out", "b.gguf",
                       "--gguf-py", "gp", "--report", "r.json"]
    import trim_vocab
    assert bg.TRIM_HF_NAME == "Qwen/Qwen3.5-0.8B"
    src = (ROOT / "scripts" / "trim_vocab.py").read_text(encoding="utf-8")
    assert f'"--hf-name", default="{bg.TRIM_HF_NAME}"' in src   # без флага — тот же токенизатор
    assert trim_vocab.DEFAULT_TEXT_GLOBS


# ---- final_recipe ----

def test_recipe_trims_by_default(tmp_path, capsys):
    assert fr.RECIPE["trim_vocab"] is True
    fr.main(["gguf", "--work", str(tmp_path), "--llama-cpp", "lc", "--bin", "lb", "--dry-run"])
    line = [ln for ln in capsys.readouterr().out.splitlines() if "build_gguf.py" in ln][0]
    assert "--trim-vocab" in line and "--types q4_0,q8_0" in line
    fr.main(["gguf", "--work", str(tmp_path), "--llama-cpp", "lc", "--bin", "lb", "--dry-run", "--no-trim-vocab"])
    line = [ln for ln in capsys.readouterr().out.splitlines() if "build_gguf.py" in ln][0]
    assert "--trim-vocab" not in line


def test_recipe_report_prints_both_files(tmp_path, capsys):
    g = tmp_path / "gguf"
    g.mkdir()
    (g / "model.gguf").write_bytes(b"trim")
    (g / "model-q4_0.gguf").write_bytes(b"full-q4_0")
    fr.main(["report", "--work", str(tmp_path)])
    out = capsys.readouterr().out
    assert fr.sha256(g / "model.gguf") in out and fr.sha256(g / "model-q4_0.gguf") in out
    assert "4 bytes" in out and "9 bytes" in out
    st = json.loads((tmp_path / "final_recipe.json").read_text(encoding="utf-8"))
    assert st["model_sha256"] == fr.sha256(g / "model.gguf")
    assert st["model_full_sha256"] == fr.sha256(g / "model-q4_0.gguf") and st["model_full_bytes"] == 9
    fr.main(["report", "--work", str(tmp_path), "--no-trim-vocab"])
    st = json.loads((tmp_path / "final_recipe.json").read_text(encoding="utf-8"))
    assert st["model_sha256"] == fr.sha256(g / "model-q4_0.gguf")


# ---- ноутбук ----

def test_notebook_trim_param():
    assert re.search(r"(?m)^TRIM_VOCAB = True\b", CELLS[1])


def test_notebook_trims_in_build_cell_and_benches_trimmed():
    build = next(s for s in CELLS if "{RECIPE} gguf" in s)
    # gguf-py из клона llama.cpp той же версии и срез в той же ячейке
    assert "git clone -q --depth 1 -b $LLAMA_TAG" in build and "/tmp/build/llama.cpp/gguf-py" in build
    assert "trimmed_from" in build
    assert "shutil.copy('/tmp/build/gguf/model.gguf', '/kaggle/working/model.gguf')" in build
    assert "shutil.copy('/tmp/build/gguf/model-q4_0.gguf', '/kaggle/working/model-full.gguf')" in build
    assert "' --no-trim-vocab'" in CODE                 # выключатель идёт в рецепт
    bench = next(s for s in CELLS if "bench.run_bench" in s)
    assert "serve('/kaggle/working/model.gguf')" in bench
    report = next(s for s in CELLS if "final_recipe.py --work {TMP} report" in s)
    assert "--full-model /kaggle/working/model-full.gguf" in report


def test_notebook_valid_nbformat():
    nbformat = pytest.importorskip("nbformat")
    nbformat.validate(nbformat.from_dict(NB))

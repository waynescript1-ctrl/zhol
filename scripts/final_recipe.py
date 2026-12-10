"""Единый рецепт финальной модели: merge -> train_lora -> build_gguf.

Один и тот же скрипт запускается и локально (`make final-recipe`), и в Kaggle-ноутбуке
`kaggle/train.ipynb`. Все параметры рецепта — в словаре RECIPE ниже; больше нигде не дублируются.

    python scripts/final_recipe.py all --llama-cpp llama.cpp --bin llama.cpp/build/bin
    python scripts/final_recipe.py merge            # только сборка train-файла и его sha256
    python scripts/final_recipe.py all --dry-run    # напечатать команды, ничего не запуская
    python scripts/final_recipe.py report           # итоговая сводка (sha256, версии, коммит)
    python scripts/final_recipe.py all --format compact ...  # модель пишет строки, JSON собирает сервис

Шаги: merge (data/train.csv + синтетика, если файл есть) -> train (LoRA + слияние в <work>/merged)
-> gguf (f16 -> imatrix -> Q4_0 и Q8_0 в <work>/gguf, затем срез словаря Q4_0 scripts/trim_vocab.py:
model.gguf = урезанная Q4_0, которая идёт в образ; model-q4_0.gguf = полная Q4_0) -> report.
--no-trim-vocab отключает срез (тогда model.gguf не собирается, основной файл — model-q4_0.gguf).
Если файла синтетики нет, обучение идёт только на data/train.csv, и об этом печатается сообщение.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RECIPE = {
    "train_csv": "data/train.csv",
    "synth_csv": "data/synth/synth_final.csv",
    "synth_share": 0.3,
    "epochs": 1,  # v1.2: одна эпоха с эталоном в сообщении (v1.1 — 2 эпохи без него)
    "lr": 2e-4,
    "bs": 2,
    "grad_accum": 8,  # 16 строк на шаг, как 4 × 4 у v1.1: с эталоном в сообщении bs 4 не помещается в 12 ГБ
    "rank": 32,
    "seed": 42,
    "targets": "q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj",
    "quant_types": "q4_0,q8_0",
    "q4_extra": "--tensor-type ssm=q8_0",  # смешанная точность: слои памяти в Q8_0 (bench/QUANT.md)
    "calib_n": 300,
    "eval_csv": "data/check.csv",
    "format": "json",
    "trim_vocab": True,
    "ref_share": 0.7,  # v1.2: у 0.7 строк train.csv эталон другой записи той же группы в сообщении задачи, как в образе; 0 — рецепт v1.1
}


def sha256(path: Path, normalize_eol: bool = False) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if normalize_eol:
            h.update(f.read().replace(b"\r\n", b"\n"))
        else:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def commit_sha() -> str:
    marker = ROOT / "SOURCE_COMMIT.txt"
    if marker.exists():
        return marker.read_text().split()[0]
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def version(pkg: str) -> str:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return "not installed"


def run(cmd: list[str], dry: bool) -> None:
    print("$", " ".join(shlex.quote(c) for c in cmd), flush=True)
    if not dry:
        subprocess.run(cmd, check=True, cwd=ROOT)


def load_state(work: Path) -> dict:
    p = work / "final_recipe.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_state(work: Path, st: dict) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "final_recipe.json").write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def train_file(a, st: dict) -> Path:
    if "train_file" in st:
        return Path(st["train_file"])
    return a.work / "train_final.csv" if (ROOT / a.synth_csv).exists() else ROOT / a.train_csv


def step_merge(a, r: dict, st: dict) -> None:
    synth = ROOT / a.synth_csv
    if synth.exists():
        out = a.work / "train_final.csv"
        a.work.mkdir(parents=True, exist_ok=True)
        run([sys.executable, "data/synth/merge_train.py", "--train", a.train_csv, "--synth", a.synth_csv,
             "--out", str(out), "--synth-share", str(r["synth_share"]),
             *(["--kk-imperative"] if a.kk_imperative else [])], a.dry_run)
        st["synth"] = "used"
        if a.kk_imperative:
            st["kk_imperative"] = True
        else:
            st.pop("kk_imperative", None)
        st["synth_share"] = r["synth_share"]
    else:
        if a.require_synth:
            raise SystemExit(f"нет {a.synth_csv}, а --require-synth задан")
        print(f"ВНИМАНИЕ: {a.synth_csv} не найден — обучение ТОЛЬКО на {a.train_csv}, без синтетики.")
        out = ROOT / a.train_csv
        st["synth"] = "absent"
        st["synth_share"] = 0
    if not a.dry_run:
        st["train_file"] = str(out)
        st["train_sha256"] = sha256(out)
        st["train_sha256_lf"] = sha256(out, normalize_eol=True)
        print(f"train-файл: {out}\n  sha256      : {st['train_sha256']}\n  sha256 (LF) : {st['train_sha256_lf']}")


def step_train(a, r: dict, st: dict) -> None:
    cmd = [sys.executable, "train/train_lora.py", "--train", str(train_file(a, st)),
           "--eval", a.eval_csv or r["eval_csv"], "--out", str(a.work / "merged"),
           "--epochs", str(r["epochs"]), "--lr", str(r["lr"]), "--bs", str(r["bs"]),
           "--grad-accum", str(r["grad_accum"]), "--rank", str(r["rank"]), "--seed", str(r["seed"]),
           "--targets", r["targets"]]
    if r["format"] != "json":  # json — без флага, команда прежних сборок не меняется
        cmd += ["--format", r["format"]]
    if r.get("ref_share"):  # 0 — без флага, команда v1.1 не меняется
        cmd += ["--ref-share", str(r["ref_share"]), "--ref-csv", a.train_csv]
    run(cmd, a.dry_run)


def step_gguf(a, r: dict, st: dict) -> None:
    if not a.llama_cpp or not a.bin:
        raise SystemExit("для gguf нужны --llama-cpp и --bin")
    cmd = [sys.executable, "scripts/build_gguf.py", str(a.work / "merged"), "--out", str(a.work / "gguf"),
           "--llama-cpp", str(a.llama_cpp), "--bin", str(a.bin), "--types", r["quant_types"],
           "--calib-n", str(r["calib_n"]), "--seed", str(r["seed"]), "--threads", str(a.threads)]
    if r.get("q4_extra"):
        cmd += [f"--q4-extra={r['q4_extra']}"]
    if r["trim_vocab"]:  # срез словаря Q4_0 -> model.gguf (gguf-py из --llama-cpp)
        cmd += ["--trim-vocab"]
    run(cmd, a.dry_run)
    write_format(a.work / "gguf", r["format"], a.dry_run)


def write_format(gguf_dir: Path, fmt: str, dry: bool) -> None:
    """model.format рядом с GGUF: сервис включает режим по этому файлу (app/tutor.py,
    detect_output_mode). Копируйте его в models/ вместе с model.gguf."""
    print(f"$ echo {fmt} > {gguf_dir / 'model.format'}", flush=True)
    if not dry:
        gguf_dir.mkdir(parents=True, exist_ok=True)
        (gguf_dir / "model.format").write_text(fmt + "\n", encoding="utf-8")


def model_paths(a, r: dict) -> tuple[Path, Path | None]:
    """Основной файл (идёт в образ) и полный Q4_0, из которого срезан словарь (None без среза)."""
    gguf = a.work / "gguf"
    if r["trim_vocab"]:
        model = Path(a.model) if a.model else gguf / "model.gguf"
        full = Path(a.full_model) if a.full_model else gguf / "model-q4_0.gguf"
        return model, full
    return (Path(a.model) if a.model else gguf / "model-q4_0.gguf"), None


def print_file(label: str, path: Path, st: dict, key: str) -> None:
    if path.exists():
        st[key + "_sha256"] = sha256(path)
        st[key + "_bytes"] = path.stat().st_size
        print(f"{label:15s}:", path, f"{st[key + '_bytes']} bytes")
        print(f"{'  sha256':15s}:", st[key + "_sha256"])
    else:
        print(f"{label:15s}: нет файла", path)


def step_report(a, r: dict, st: dict) -> None:
    model, full = model_paths(a, r)
    st.update(commit=commit_sha(), torch=version("torch"), transformers=version("transformers"),
              peft=version("peft"), recipe=r)
    print("---- итог рецепта ----")
    print("commit         :", st["commit"])
    print("synth          :", st.get("synth", "?"), f"(доля {st.get('synth_share', '?')})")
    print("format         :", r["format"])
    print("train sha256   :", st.get("train_sha256", "?"))
    print("train sha256 LF:", st.get("train_sha256_lf", "?"))
    print("trim_vocab     :", r["trim_vocab"])
    print_file("model.gguf" + (" (срез)" if full else ""), model, st, "model")
    if full:
        print_file("полный Q4_0", full, st, "model_full")
    print("torch          :", st["torch"])
    print("transformers   :", st["transformers"])
    print("peft           :", st["peft"])
    print("recipe         :", json.dumps(r))
    print("Сравнение с локальной сборкой: sha256 train-файла (должен совпасть) и метрики бенча; "
          "sha256 модели при другом GPU не совпадёт.")


STEPS = {"merge": step_merge, "train": step_train, "gguf": step_gguf, "report": step_report}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=[*STEPS, "all"])
    ap.add_argument("--work", type=Path, default=Path("build"), help="рабочая папка (merged, gguf, train_final.csv)")
    ap.add_argument("--train-csv", default=RECIPE["train_csv"])
    ap.add_argument("--synth-csv", default=RECIPE["synth_csv"])
    ap.add_argument("--synth-share", type=float, default=RECIPE["synth_share"])
    ap.add_argument("--eval-csv", default=None, help="набор для eval при обучении (по умолчанию data/check.csv)")
    ap.add_argument("--epochs", type=float, default=None, help="только для smoke-проверки, не для финала")
    ap.add_argument("--calib-n", type=int, default=None, help="только для smoke-проверки, не для финала")
    ap.add_argument("--llama-cpp", type=Path, default=None)
    ap.add_argument("--bin", type=Path, default=None)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--model", default=None,
                    help="путь к model.gguf для report (по умолчанию <work>/gguf/model.gguf, "
                         "без среза — <work>/gguf/model-q4_0.gguf)")
    ap.add_argument("--full-model", default=None,
                    help="полный Q4_0 для report (по умолчанию <work>/gguf/model-q4_0.gguf)")
    ap.add_argument("--no-trim-vocab", action="store_true",
                    help="не срезать словарь: основной файл — полный Q4_0 (model-q4_0.gguf)")
    ap.add_argument("--require-synth", action="store_true", help="ошибка, если файла синтетики нет")
    ap.add_argument("--format", choices=["json", "compact"], default=RECIPE["format"],
                    help="формат ответа модели; compact — строки, JSON собирает сервис")
    ap.add_argument("--kk-imperative", action="store_true",
                    help="merge: kk-шаги из 3-го лица в повелительное (по умолчанию выкл, рецепт F2 без него)")
    ap.add_argument("--ref-share", type=float, nargs="?", const=0.7, default=RECIPE["ref_share"],
                    help="train: доля строк train.csv с эталоном другой записи той же группы в сообщении "
                         "задачи, как в образе (FEWSHOT_PLACE=inline); без значения — 0.7; по умолчанию 0")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    a.work = a.work if a.work.is_absolute() else ROOT / a.work

    r = dict(RECIPE, synth_share=a.synth_share, format=a.format, ref_share=a.ref_share)
    if a.no_trim_vocab:
        r["trim_vocab"] = False
    if a.epochs is not None:
        r["epochs"] = a.epochs
    if a.calib_n is not None:
        r["calib_n"] = a.calib_n
    st = load_state(a.work)
    for s in (list(STEPS) if a.step == "all" else [a.step]):
        print(f"==== шаг: {s} ====", flush=True)
        STEPS[s](a, r, st)
        if not a.dry_run:
            save_state(a.work, st)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Сборка GGUF из слитой HF-модели: f16 -> imatrix на наших текстах -> кванты.

    python scripts/build_gguf.py MERGED_DIR --out OUT_DIR \
        --llama-cpp path/to/llama.cpp --bin path/to/llama-bin

Шаги:
  1. проверка папки MERGED_DIR: один model.safetensors, без *.index.json, шардов и файлов адаптера
     (остатки исходных весов конвертер может подхватить вместо слитых);
  2. convert_hf_to_gguf.py -> OUT/model-f16.gguf (временный, удаляется без --keep-f16);
  3. калибровочный текст OUT/calib.txt: записи из CSV в том виде, в каком их видит модель в
     сервисе (системный промпт и сообщение пользователя из app/tutor.py build_messages, чат-шаблон
     модели без «размышлений»), плюс эталонный ответ в формате вывода модели (--format: json
     или compact; по умолчанию — из MERGED_DIR/model.format, нет файла — json);
     поровну ru и kk, выбор по --seed;
  4. llama-imatrix -> OUT/imatrix.dat;
  5. llama-quantize -> OUT/model-<тип>.gguf для каждого --types (imatrix для 4-битных типов);
  6. с --trim-vocab: срез словаря Q4_0 тем же scripts/trim_vocab.py, что `make trim-vocab`
     (параметры по умолчанию, gguf-py из --llama-cpp/gguf-py, токенизатор Qwen/Qwen3.5-0.8B из кэша HF)
     -> OUT/model.gguf; полный Q4_0 остаётся рядом как OUT/model-q4_0.gguf, отчёт среза —
     OUT/trim_vocab.json (docs/VOCAB.md);
  7. OUT/build_gguf.json: размеры и sha256 файлов, параметры сборки.

Скрипт ничего не скачивает: llama.cpp (конвертер) и бинарники llama.cpp должны быть на месте.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# типы, для которых imatrix применяется; Q8_0 и F16 квантуются без неё
IMATRIX_TYPES = {"Q4_0", "IQ4_NL", "Q4_K_M", "Q4_K_S", "Q5_K_M", "Q5_K_S", "IQ4_XS", "Q3_K_M", "Q2_K"}


def fail(msg: str) -> None:
    print(f"build_gguf: ошибка: {msg}", file=sys.stderr)
    sys.exit(1)


def check_merged(d: Path) -> Path:
    """Папка должна содержать ровно одну слитую копию весов."""
    if not d.is_dir():
        fail(f"нет папки {d}")
    if not (d / "config.json").exists():
        fail(f"в {d} нет config.json")
    bad = []
    bad += [p.name for p in d.glob("*.index.json")]
    bad += [p.name for p in d.iterdir() if re.search(r"-\d{5}-of-\d{5}\.(safetensors|bin)$", p.name)]
    bad += [p.name for p in d.iterdir() if p.name.startswith("adapter_")]
    bad += [p.name for p in d.glob("pytorch_model*.bin")]
    if bad:
        fail(f"в {d} остатки исходных весов или адаптера: {', '.join(sorted(set(bad)))}. "
             "Конвертер может взять их вместо слитых весов; сохраните merged в чистую папку.")
    weights = sorted(p.name for p in d.glob("*.safetensors"))
    if weights != ["model.safetensors"]:
        fail(f"в {d} ожидается ровно model.safetensors, найдено: {weights or 'ничего'}")
    return d / "model.safetensors"


def find_tool(bin_dir: Path, name: str) -> str:
    for cand in (bin_dir / name, bin_dir / f"{name}.exe"):
        if cand.exists():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    fail(f"не найден {name} (папка --bin {bin_dir})")


def run(cmd: list[str], env: dict | None = None) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    t = time.time()
    res = subprocess.run([str(c) for c in cmd], env=env)
    if res.returncode != 0:
        fail(f"команда завершилась с кодом {res.returncode}: {cmd[0]}")
    print(f"  ({time.time() - t:.0f} с)", flush=True)


def calib_rows(csv_path: Path, n: int, seed: int) -> list[dict]:
    with csv_path.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("ref_diagnosis") and r.get("ref_hints")]
    by_lang: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: int(r["id"]) if r["id"].isdigit() else r["id"]):
        by_lang.setdefault(r["language"], []).append(r)
    rng = random.Random(seed)
    picked = []
    langs = sorted(by_lang)
    for i, lang in enumerate(langs):
        want = n // len(langs) + (1 if i < n % len(langs) else 0)
        pool = by_lang[lang]
        picked += rng.sample(pool, min(want, len(pool)))
    rng.shuffle(picked)
    return picked


def calib_format(merged: Path, fmt: str = "auto") -> str:
    """Формат цели калибровки: явный --format или model.format рядом со слитыми весами
    (его пишет train/train_lora.py); нет файла — json."""
    from app.tutor import OUTPUT_MODES

    if fmt != "auto":
        if fmt not in OUTPUT_MODES:
            fail(f"--format {fmt!r}: нужен auto или один из {OUTPUT_MODES}")
        return fmt
    try:
        value = (merged / "model.format").read_text(encoding="utf-8").strip().lower()
    except OSError:
        return "json"
    return value if value in OUTPUT_MODES else "json"


def calib_text(rows: list[dict], tok, fmt: str = "json") -> str:
    """Промпт сервиса в режиме fmt (без примеров) и цель обучения в том же формате
    (train/targets.py): imatrix должна видеть те же токены, что модель генерирует в сервисе."""
    from train.targets import prompt_messages, target_text

    end = "<|im_end|>\n" if "<|im_end|>" in (tok.chat_template or "") else (tok.eos_token or "") + "\n"
    parts = []
    for row in rows:
        prompt = tok.apply_chat_template(prompt_messages(row, fmt), tokenize=False,
                                         add_generation_prompt=True, enable_thinking=False)
        parts.append(prompt + target_text(row, fmt) + end)
    return "".join(parts)


def write_calib(merged: Path, csv_path: Path, n: int, seed: int, out: Path, fmt: str = "json") -> dict:
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(str(merged))
    rows = calib_rows(csv_path, n, seed)
    text = calib_text(rows, tok, fmt)
    out.write_text(text, encoding="utf-8")
    n_tok = len(tok(text, add_special_tokens=False)["input_ids"])
    langs = {}
    for r in rows:
        langs[r["language"]] = langs.get(r["language"], 0) + 1
    info = {"csv": str(csv_path), "format": fmt, "rows": len(rows), "by_language": langs, "seed": seed,
            "tokens": n_tok, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    print(f"калибровка ({fmt}): {len(rows)} записей {langs}, {n_tok} токенов -> {out}", flush=True)
    return info


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


TRIM_SRC = "model-q4_0.gguf"   # из этого файла режется словарь (полный Q4_0)
TRIM_OUT = "model.gguf"        # урезанная Q4_0: файл, который идёт в образ и в релиз
TRIM_HF_NAME = "Qwen/Qwen3.5-0.8B"


def trim_cmd(src: Path, dst: Path, gguf_py: Path, report: Path, hf_name: str = TRIM_HF_NAME,
             python: str = sys.executable) -> list:
    """Команда среза: та же, что `make trim-vocab MODEL=src OUT=dst GGUF_PY=gguf_py`
    (scripts/trim_vocab.py с параметрами по умолчанию), плюс отчёт в JSON."""
    cmd = [python, ROOT / "scripts" / "trim_vocab.py", "--model", src, "--out", dst,
           "--gguf-py", gguf_py, "--report", report]
    if hf_name != TRIM_HF_NAME:
        cmd += ["--hf-name", hf_name]
    return cmd


def trim_step(out: Path, gguf_py: Path, hf_name: str = TRIM_HF_NAME) -> dict:
    """OUT/model-q4_0.gguf -> OUT/model.gguf со срезанным словарём; запись для build_gguf.json."""
    src, dst, report = out / TRIM_SRC, out / TRIM_OUT, out / "trim_vocab.json"
    if not src.exists():
        fail(f"для --trim-vocab нужен {src}: добавьте q4_0 в --types")
    if not (gguf_py / "gguf").is_dir():
        fail(f"нет gguf-py в {gguf_py} (нужен llama.cpp той же версии, что бинарники)")
    run(trim_cmd(src, dst, gguf_py, report, hf_name))
    rep = json.loads(report.read_text(encoding="utf-8"))
    return {"type": "Q4_0", "imatrix": True, "trimmed_from": TRIM_SRC,
            "tokens": rep["tokens_after"], "tokens_before": rep["tokens_before"],
            "bytes": dst.stat().st_size, "sha256": sha256(dst)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("merged", type=Path, help="папка слитой HF-модели")
    ap.add_argument("--out", type=Path, default=ROOT / "models")
    ap.add_argument("--llama-cpp", type=Path, default=Path(os.getenv("LLAMA_CPP", "llama.cpp")),
                    help="исходники llama.cpp (нужен convert_hf_to_gguf.py)")
    ap.add_argument("--bin", type=Path, default=Path(os.getenv("LLAMA_BIN_DIR", ".")),
                    help="папка с llama-imatrix и llama-quantize")
    ap.add_argument("--python", default=sys.executable, help="python для конвертера")
    ap.add_argument("--calib-csv", type=Path, default=ROOT / "data" / "train.csv")
    ap.add_argument("--calib-n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--types", default="q4_0,iq4_nl,q4_k_m,q8_0")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--imatrix-ctx", type=int, default=512)
    ap.add_argument("--keep-f16", action="store_true")
    ap.add_argument("--q4-extra", default="",
                    help="доп. флаги llama-quantize только для Q4_0 (смешанная точность), например "
                         "'--token-embedding-type q8_0 --output-tensor-type q8_0 --tensor-type ssm=q8_0'")
    ap.add_argument("--format", default="auto",
                    help="формат цели в калибровке imatrix: json, compact или auto (MERGED_DIR/model.format)")
    ap.add_argument("--trim-vocab", action="store_true",
                    help="после квантования срезать словарь Q4_0 (scripts/trim_vocab.py) -> OUT/model.gguf; "
                         "полный Q4_0 остаётся OUT/model-q4_0.gguf (docs/VOCAB.md)")
    ap.add_argument("--gguf-py", type=Path, default=None,
                    help="gguf-py для среза (по умолчанию --llama-cpp/gguf-py)")
    ap.add_argument("--trim-hf-name", default=TRIM_HF_NAME,
                    help="токенизатор HF для среза (из локального кэша)")
    args = ap.parse_args()

    merged = args.merged.resolve()
    check_merged(merged)
    convert = args.llama_cpp / "convert_hf_to_gguf.py"
    if not convert.exists():
        fail(f"нет {convert} (--llama-cpp)")
    imatrix_bin = find_tool(args.bin, "llama-imatrix")
    quantize_bin = find_tool(args.bin, "llama-quantize")
    types = [t.strip().upper() for t in args.types.split(",") if t.strip()]
    gguf_py = (args.gguf_py or args.llama_cpp / "gguf-py").resolve()
    if args.trim_vocab:  # проверить до долгой сборки
        if "Q4_0" not in types:
            fail("--trim-vocab режет Q4_0: добавьте q4_0 в --types")
        if not (gguf_py / "gguf").is_dir():
            fail(f"нет gguf-py в {gguf_py} (--gguf-py или --llama-cpp)")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    f16 = out / "model-f16.gguf"
    run([args.python, convert, merged, "--outtype", "f16", "--outfile", f16],
        env={**os.environ, "HF_HUB_OFFLINE": "1"})

    calib = out / "calib.txt"
    calib_info = write_calib(merged, args.calib_csv, args.calib_n, args.seed, calib,
                             calib_format(merged, args.format))

    imat = out / "imatrix.dat"
    if any(t in IMATRIX_TYPES for t in types):
        run([imatrix_bin, "-m", f16, "-f", calib, "-o", imat, "--output-format", "dat",
             "--parse-special", "-c", args.imatrix_ctx, "-t", args.threads, "-ngl", "0"])

    files = {}
    for t in types:
        dst = out / f"model-{t.lower()}.gguf"
        cmd = [quantize_bin]
        if t in IMATRIX_TYPES:
            cmd += ["--imatrix", imat]
        extra = args.q4_extra.split() if t.upper() == "Q4_0" and args.q4_extra.strip() else []
        run(cmd + extra + [f16, dst, t, args.threads])
        files[dst.name] = {"type": t, "imatrix": t in IMATRIX_TYPES, "bytes": dst.stat().st_size,
                           "sha256": sha256(dst)}
        if extra:
            files[dst.name]["quantize_extra"] = " ".join(extra)

    if not args.keep_f16:
        f16.unlink()
    if args.trim_vocab:
        files[TRIM_OUT] = trim_step(out, gguf_py, args.trim_hf_name)
    manifest = {"merged": str(merged), "weights_sha256": sha256(merged / "model.safetensors"),
                "calibration": calib_info, "imatrix_ctx": args.imatrix_ctx, "files": files,
                "trim_vocab": args.trim_vocab,
                "seconds": round(time.time() - t0)}
    (out / "build_gguf.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nготово:")
    for name, f in files.items():
        extra = f"  словарь {f['tokens']} из {f['tokens_before']}" if "trimmed_from" in f else ""
        print(f"  {name:24s} {f['bytes'] / 2**20:8.1f} MiB  imatrix={f['imatrix']}{extra}")


if __name__ == "__main__":
    main()

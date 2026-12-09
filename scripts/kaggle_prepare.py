"""Готовит kaggle/train.ipynb к публичному прогону: подставляет COMMIT и ожидаемые sha256, проверяет ноутбук.

Одна команда (из корня репозитория, после того как main запушен):

  python scripts/kaggle_prepare.py --model models/model.gguf --bench-json bench_results.json

Что делает:
  1. COMMIT = полный sha `--ref` (по умолчанию origin/main, если его нет — main);
  2. если SYNTH_SHARE > 0 и SYNTH_SOURCE = 'repo' — проверяет, что data/synth/synth_final.csv есть в этом коммите,
     печатает размер и sha256 (EXPECTED_SYNTH_SHA256);
  3. считает EXPECTED_TRAIN_SHA256: выгружает коммит (git archive) во временную папку и запускает там
     `scripts/final_recipe.py merge` — тот же шаг, что в ноутбуке (только CSV, без GPU);
  4. EXPECTED_SHA256 — из `--expected-sha256` или sha256 файла `--model`; EXPECTED_METRICS — из `--bench-json`;
  5. пишет параметры в первую ячейку, валидирует ноутбук nbformat, обновляет dataset_sources в
     kaggle/kernel-metadata.json и печатает команды для загрузки. Сам ничего не загружает.

`--check` — только проверить ноутбук (валидность, параметры), ничего не менять.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NB = ROOT / "kaggle" / "train.ipynb"
META = ROOT / "kaggle" / "kernel-metadata.json"
PARAM_CELL = 1   # индекс ячейки параметров
METRIC_KEYS = ("json_ok", "leak", "lang_ok", "fallback")
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")


class PrepareError(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"ОШИБКА: {msg}")


def git(*args: str, binary: bool = False):
    # core.autocrlf=false: файлы выгрузки — байты коммита, как у git clone на Linux в Kaggle
    p = subprocess.run(["git", "-C", str(ROOT), "-c", "core.autocrlf=false", *args], capture_output=True, check=False)
    if p.returncode:
        raise PrepareError(f"git {' '.join(args)}: {p.stderr.decode('utf-8', 'replace').strip()}")
    return p.stdout if binary else p.stdout.decode("utf-8").strip()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- ноутбук ----

def load_nb(path: Path = NB) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def param_source(nb: dict) -> str:
    return "".join(nb["cells"][PARAM_CELL]["source"])


def get_param(nb: dict, name: str):
    """Значение параметра первой ячейки (литерал Python) или None, если строки нет."""
    import ast
    m = re.search(rf"(?m)^{name}\s*=\s*(.+?)(\s+#.*)?$", param_source(nb))
    return ast.literal_eval(m.group(1).strip()) if m else None


def set_params(nb: dict, values: dict) -> dict:
    """Заменяет значения в строках `NAME = ...` ячейки параметров, комментарии сохраняются."""
    text = param_source(nb)
    for name, value in values.items():
        pat = re.compile(rf"(?m)^({name}\s*=\s*)(.+?)(\s+#.*)?$")
        if not pat.search(text):
            raise PrepareError(f"в первой ячейке нет параметра {name}")
        lit = json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else repr(value)
        text = pat.sub(lambda m: m.group(1) + lit + (m.group(3) or ""), text, count=1)
    lines = text.split("\n")
    nb["cells"][PARAM_CELL]["source"] = [ln + "\n" for ln in lines[:-1]] + [lines[-1]]
    return nb


def validate_nb(nb: dict) -> None:
    try:
        import nbformat
    except ImportError:
        raise PrepareError("нужен nbformat для проверки ноутбука: pip install nbformat") from None
    nbformat.validate(nbformat.from_dict(nb))
    code = "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    compile(re.sub(r"(?m)^(\s*)!.*$", r"\1pass", code), "train.ipynb", "exec")
    for name in ("REPO_URL", "COMMIT", "EXPECTED_SHA256", "SYNTH_SOURCE", "SYNTH_SHARE", "SYNTH_CSV"):
        if get_param(nb, name) is None:
            raise PrepareError(f"в ноутбуке нет параметра {name}")


def save_nb(nb: dict, path: Path = NB) -> None:
    path.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ---- данные коммита ----

def resolve_commit(ref: str | None) -> str:
    if ref is None:
        try:
            ref = "origin/main"
            git("rev-parse", "--verify", "-q", ref)
        except PrepareError:
            ref = "main"
    sha = git("rev-parse", "--verify", f"{ref}^{{commit}}")
    if not HEX40.fullmatch(sha):
        raise PrepareError(f"не получилось полного sha для {ref}: {sha}")
    return sha


def blob_in_commit(sha: str, path: str) -> bytes | None:
    p = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{sha}:{path}"], capture_output=True)
    return git("show", f"{sha}:{path}", binary=True) if p.returncode == 0 else None


def train_sha_at(sha: str, synth_csv: str, synth_share: float, synth_file: Path | None) -> str:
    """Выгружает коммит и запускает там шаг merge единого рецепта; возвращает sha256 train-файла."""
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "src"
        tree.mkdir()
        with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", sha, binary=True))) as tf:
            tf.extractall(tree, filter="data")
        (tree / "SOURCE_COMMIT.txt").write_text(sha + "\n")
        if synth_file:
            (tree / synth_csv).parent.mkdir(parents=True, exist_ok=True)
            (tree / synth_csv).write_bytes(synth_file.read_bytes())
        cmd = [sys.executable, "scripts/final_recipe.py", "--work", str(Path(tmp) / "w"),
               "--synth-csv", synth_csv, "--synth-share", str(synth_share), "merge"]
        if synth_share > 0:
            cmd.append("--require-synth")
        p = subprocess.run(cmd, cwd=tree, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise PrepareError(f"merge в выгрузке коммита упал:\n{p.stdout[-1500:]}\n{p.stderr[-1500:]}")
        st = json.loads((Path(tmp) / "w" / "final_recipe.json").read_text(encoding="utf-8"))
        return st["train_sha256"]


def load_metrics(path: Path) -> dict:
    m = json.loads(path.read_text(encoding="utf-8")).get("metrics", {})
    out = {k: round(float(m[k]), 4) for k in METRIC_KEYS if k in m}
    if not out:
        raise PrepareError(f"в {path} нет metrics с ключами {METRIC_KEYS}")
    if m.get("records", 0) < 50:
        print(f"ВНИМАНИЕ: в {path} всего {m.get('records')} записей — эталон метрик слабый (нужен полный бенч)")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ref", default=None, help="ветка или sha релиза (по умолчанию origin/main, иначе main)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--expected-sha256", default="", help="sha256 model.gguf из релиза")
    g.add_argument("--model", type=Path, default=None, help="файл model.gguf релиза: sha256 считается по нему")
    ap.add_argument("--bench-json", type=Path, default=None, help="bench_results.json полного бенча релизной модели")
    ap.add_argument("--synth-source", choices=("repo", "dataset", "none"), default=None,
                    help="переопределить SYNTH_SOURCE ноутбука")
    ap.add_argument("--synth-dataset", default="", help="slug Kaggle Dataset с синтетикой (для --synth-source dataset)")
    ap.add_argument("--synth-file", type=Path, default=None,
                    help="локальная копия файла из датасета синтетики: для sha256 и EXPECTED_TRAIN_SHA256")
    ap.add_argument("--code-dataset", default="", help="slug Kaggle Dataset с выгрузкой кода (запасной путь)")
    ap.add_argument("--no-train-sha", action="store_true", help="не считать EXPECTED_TRAIN_SHA256")
    ap.add_argument("--notebook", type=Path, default=NB)
    ap.add_argument("--metadata", type=Path, default=META)
    ap.add_argument("--check", action="store_true", help="только проверить ноутбук")
    a = ap.parse_args(argv)

    nb = load_nb(a.notebook)
    validate_nb(nb)
    if a.check:
        print(f"ноутбук валиден: {a.notebook}; COMMIT = {get_param(nb, 'COMMIT')!r}")
        return 0

    sha = resolve_commit(a.ref)
    print("COMMIT        :", sha, "|", git("log", "-1", "--format=%s", sha))
    remote = subprocess.run(["git", "-C", str(ROOT), "branch", "-r", "--contains", sha],
                            capture_output=True, text=True).stdout.split()
    if not remote:
        print("ВНИМАНИЕ: коммит не найден ни в одной удалённой ветке — сначала git push, иначе Kaggle его не скачает")

    share = float(get_param(nb, "SYNTH_SHARE"))
    synth_csv = get_param(nb, "SYNTH_CSV")
    source = a.synth_source or get_param(nb, "SYNTH_SOURCE")
    params: dict = {"COMMIT": sha, "SYNTH_SOURCE": source, "CODE_DATASET": a.code_dataset}
    synth_file = None
    if share > 0:
        if source == "repo":
            blob = blob_in_commit(sha, synth_csv)
            if blob is None:
                raise PrepareError(f"SYNTH_SHARE = {share}, а {synth_csv} нет в коммите {sha[:7]}: "
                                   f"закоммить файл (git add -f {synth_csv}) или --synth-source dataset")
            params["EXPECTED_SYNTH_SHA256"] = sha256_bytes(blob)
            print(f"синтетика     : {synth_csv} в коммите, {len(blob)} байт, sha256 {params['EXPECTED_SYNTH_SHA256']}")
        elif source == "dataset":
            if not a.synth_dataset or not a.synth_file:
                raise PrepareError("--synth-source dataset требует --synth-dataset и --synth-file")
            synth_file = a.synth_file
            params["SYNTH_DATASET"] = a.synth_dataset
            params["EXPECTED_SYNTH_SHA256"] = sha256_file(synth_file)
            print(f"синтетика     : датасет {a.synth_dataset}, sha256 {params['EXPECTED_SYNTH_SHA256']}")
        else:
            raise PrepareError(f"SYNTH_SHARE = {share} > 0, а SYNTH_SOURCE = {source!r}")
    if not a.no_train_sha:
        params["EXPECTED_TRAIN_SHA256"] = train_sha_at(sha, synth_csv, share, synth_file)
        print("train sha256  :", params["EXPECTED_TRAIN_SHA256"], "(merge в выгрузке коммита)")

    exp = a.expected_sha256.strip().lower()
    if a.model:
        exp = sha256_file(a.model)
        print(f"model.gguf    : {a.model} sha256 {exp}")
    if exp and not HEX64.fullmatch(exp):
        raise PrepareError(f"EXPECTED_SHA256 не похож на sha256: {exp}")
    if not exp:
        print("ВНИМАНИЕ: EXPECTED_SHA256 не задан — ноутбук только напечатает sha256 модели")
    params["EXPECTED_SHA256"] = exp
    if a.bench_json:
        params["EXPECTED_METRICS"] = load_metrics(a.bench_json)
        print("метрики       :", params["EXPECTED_METRICS"])

    set_params(nb, params)
    validate_nb(nb)
    save_nb(nb, a.notebook)
    print("ноутбук       :", a.notebook, "— параметры записаны, nbformat валиден")

    meta = json.loads(a.metadata.read_text(encoding="utf-8"))
    meta["dataset_sources"] = [d for d in (a.code_dataset, params.get("SYNTH_DATASET", "")) if d]
    a.metadata.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    kid = meta["id"]
    print("метаданные    :", a.metadata, "dataset_sources =", meta["dataset_sources"])

    print("\nКоманды для загрузки (выполнить вручную):")
    print(f"  git add kaggle/train.ipynb kaggle/kernel-metadata.json && git commit -m \"Kaggle notebook: pin {sha[:7]}\" && git push")
    print("  kaggle kernels push -p kaggle")
    print(f"  kaggle kernels status {kid}")
    print(f"  kaggle kernels output {kid} -p out/")
    print("  python -c \"import hashlib,sys;print(hashlib.sha256(open('out/model.gguf','rb').read()).hexdigest())\"")
    print("В веб-интерфейсе после push: Settings — Accelerator GPU T4, Internet On; Sharing — Public.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

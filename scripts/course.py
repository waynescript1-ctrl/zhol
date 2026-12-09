#!/usr/bin/env python3
"""Учебный пакет -> обновлённый репетитор одной командой.

Учебный пакет — папка courses/<имя>/:
  course.json (или course.yaml) — название, предмет, языки, темы, автор, источник и его лицензия;
  tasks.csv — задачи в формате data/synth/tasks_new_topics.csv (ref_* можно оставить пустыми);
  gen.py — необязательно: генератор tasks.csv (тогда валидатор сверяет, что файл свежий).

    python scripts/course.py validate courses/electricity
    python scripts/course.py build courses/electricity                 # показать план (dry-run)
    python scripts/course.py build courses/electricity --run           # выполнить всё
    python scripts/course.py build courses/electricity --run --teacher stub --stop-before train

Цепочка build: validate -> split (15 % по темам и языкам в отложенную часть) -> refs
(gen_refs на обучающей части) -> refs_holdout (эталоны отложенной части) -> merge (merge_train)
-> train (train_lora, рецепт ho1) -> gguf (build_gguf) -> bench (run_bench на отложенной части)
-> score (score_ref) -> report (courses/<имя>/REPORT.md). Промежуточные файлы — courses/<имя>/build/.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import random
import re
import shlex
import subprocess
import sys
import threading
import time
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "data" / "synth"))

import gen_refs as g  # noqa: E402
from app.leak import _as_number, _interval, is_same_answer  # noqa: E402

COLUMNS = g.COLUMNS
SUBJECTS = {"math", "physics", "chemistry", "informatics"}
LANGS = {"ru", "kk"}
KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")
REQUIRED = ["name", "title", "subject", "languages", "topics", "author", "source"]
BALANCE_TOL = 0.10      # |ru − kk| / всего, больше — ошибка
HO1_TARGETS = "q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj"
STEPS = ["validate", "split", "refs", "refs_holdout", "merge", "train", "gguf", "bench",
         "score", "report"]
ID_SOURCES = [ROOT / "data" / "train.csv", ROOT / "data" / "check.csv",
              ROOT / "data" / "synth" / "tasks_new_topics.csv"]


# ---------------------------------------------------------------- пакет


def load_course(folder: Path) -> dict:
    js, ym = folder / "course.json", folder / "course.yaml"
    if js.exists():
        return json.loads(js.read_text(encoding="utf-8"))
    if ym.exists():
        try:
            import yaml  # type: ignore
        except ImportError as e:
            raise SystemExit("course.yaml требует PyYAML (pip install pyyaml) или используйте course.json") from e
        return yaml.safe_load(ym.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"нет {js.name} или {ym.name} в {folder}")


def read_tasks(folder: Path) -> tuple[list[str], list[dict]]:
    with open(folder / "tasks.csv", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        return list(rd.fieldnames or []), list(rd)


def _norm_task(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def computable(answer: str) -> bool:
    """Ответ — число, дробь или интервал (то, что сравнивает app.leak)."""
    a = answer.strip()
    return bool(a) and (_as_number(a) is not None or _interval(a) is not None)


def known_ids() -> set[str]:
    ids: set[str] = set()
    for p in ID_SOURCES:
        if p.exists():
            with open(p, encoding="utf-8") as fh:
                ids |= {r["id"] for r in csv.DictReader(fh)}
    return ids


def run_generator(folder: Path, course: dict) -> list[dict] | None:
    gen = course.get("generator")
    if not gen or not (folder / gen).exists():
        return None
    spec = importlib.util.spec_from_file_location(f"course_gen_{course['name']}", folder / gen)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod.build()


@dataclass
class Check:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate(folder: Path, regen: bool = True) -> Check:
    c = Check()
    try:
        course = load_course(folder)
    except FileNotFoundError as e:
        c.errors.append(str(e))
        return c
    for k in REQUIRED:
        if not course.get(k):
            c.errors.append(f"course: нет поля «{k}»")
    if course.get("subject") and course["subject"] not in SUBJECTS:
        c.errors.append(f"course: предмет {course['subject']!r} не из {sorted(SUBJECTS)}")
    langs = set(course.get("languages") or [])
    if langs - LANGS:
        c.errors.append(f"course: языки {sorted(langs - LANGS)} не поддерживаются (только ru, kk)")
    src = course.get("source") or {}
    if isinstance(src, dict) and not src.get("license"):
        c.errors.append("course: в source нет лицензии источника (license)")
    if not (folder / "tasks.csv").exists():
        c.errors.append("нет tasks.csv")
        return c

    header, rows = read_tasks(folder)
    missing, extra = [k for k in COLUMNS if k not in header], [k for k in header if k not in COLUMNS]
    if missing:
        c.errors.append(f"tasks.csv: нет колонок {missing}")
    if extra:
        c.errors.append(f"tasks.csv: лишние колонки {extra}")
    if missing:
        return c

    topics = set(course.get("topics") or [])
    taken = known_ids()
    seen_id: set[str] = set()
    seen_task: dict[str, str] = {}
    for i, r in enumerate(rows, start=2):  # строка 1 — заголовок
        where = f"tasks.csv:{i} (id {r['id']})"
        if not r["id"].strip().isdigit():
            c.errors.append(f"{where}: id не целое число")
        elif r["id"] in seen_id:
            c.errors.append(f"{where}: повтор id")
        elif r["id"] in taken:
            c.errors.append(f"{where}: id уже занят в data/ (выберите другой id_start)")
        seen_id.add(r["id"])
        if r["language"] not in LANGS or (langs and r["language"] not in langs):
            c.errors.append(f"{where}: язык {r['language']!r}")
        if course.get("subject") and r["subject"] != course["subject"]:
            c.errors.append(f"{where}: предмет {r['subject']!r} ≠ {course['subject']!r}")
        if not r["topic"].strip():
            c.errors.append(f"{where}: пустая тема")
        elif topics and r["topic"] not in topics:
            c.errors.append(f"{where}: тема «{r['topic']}» не перечислена в course")
        if not r["task"].strip():
            c.errors.append(f"{where}: пустое условие")
        else:
            key = _norm_task(r["task"])
            if key in seen_task:
                c.errors.append(f"{where}: дубль условия (id {seen_task[key]})")
            seen_task[key] = r["id"]
            has_kk = any(ch in KK_LETTERS for ch in r["task"])
            if r["language"] == "kk" and not has_kk:
                c.errors.append(f"{where}: условие kk без казахских букв")
            if r["language"] == "ru" and has_kk:
                c.errors.append(f"{where}: в условии ru казахские буквы")
        ans, stu = r["correct_answer"].strip(), r["student_answer"].strip()
        if not ans:
            c.errors.append(f"{where}: пустой верный ответ")
        elif not computable(ans):
            c.warnings.append(f"{where}: верный ответ «{ans}» не число — сверка только по тексту")
        if not stu:
            c.errors.append(f"{where}: пустой ответ ученика")
        if r["is_correct"] not in ("true", "false"):
            c.errors.append(f"{where}: is_correct должен быть true или false")
        elif ans and stu:
            same = is_same_answer(stu, ans)
            if (r["is_correct"] == "true") != same:
                c.errors.append(f"{where}: is_correct={r['is_correct']}, а ответ ученика "
                                f"{'совпадает' if same else 'не совпадает'} с верным")
            if r["is_correct"] == "false" and not r["error_type"].strip():
                c.errors.append(f"{where}: неверный ответ без error_type")
            if r["is_correct"] == "true" and r["error_type"].strip():
                c.errors.append(f"{where}: верный ответ с error_type")

    by_lang = Counter(r["language"] for r in rows)
    n = len(rows)
    if n and langs == LANGS and abs(by_lang["ru"] - by_lang["kk"]) > BALANCE_TOL * n:
        c.errors.append(f"баланс языков: ru {by_lang['ru']}, kk {by_lang['kk']} "
                        f"(допуск {BALANCE_TOL:.0%} от {n})")
    per_topic: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        per_topic[r["topic"]][r["language"]] += 1
    for t, cnt in per_topic.items():
        if langs == LANGS and cnt["ru"] != cnt["kk"]:
            c.warnings.append(f"тема «{t}»: ru {cnt['ru']}, kk {cnt['kk']}")
    for t in sorted(topics - set(per_topic)):
        c.warnings.append(f"тема «{t}» из course без задач")

    if regen and not c.errors:
        fresh = run_generator(folder, course)
        if fresh is not None:
            norm = [{k: str(v) for k, v in r.items()} for r in fresh]
            if norm != [{k: r[k] for k in COLUMNS} for r in rows]:
                c.errors.append(f"tasks.csv не совпадает с выводом {course['generator']}: "
                                f"перезапустите генератор")

    c.stats = {"tasks": n, "ru": by_lang["ru"], "kk": by_lang["kk"], "topics": len(per_topic),
               "correct_student": sum(r["is_correct"] == "true" for r in rows),
               "error_types": len({r["error_type"] for r in rows if r["error_type"]})}
    return c


# ---------------------------------------------------------------- отложенная часть


def split(rows: list[dict], share: float, seed: int) -> tuple[list[dict], list[dict]]:
    """По каждой паре (тема, язык) в отложенную часть идёт round(n·share), но не меньше 1
    (если в группе хотя бы 2 задачи). Выбор детерминирован seed. Порядок строк сохраняется."""
    rng = random.Random(seed)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["topic"], r["language"])].append(r)
    hold: set[str] = set()
    for key in sorted(groups):
        grp = sorted(groups[key], key=lambda r: int(r["id"]))
        k = max(1, round(len(grp) * share)) if len(grp) >= 2 else 0
        hold |= {r["id"] for r in rng.sample(grp, k)}
    return [r for r in rows if r["id"] not in hold], [r for r in rows if r["id"] in hold]


def write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------- план


@dataclass
class Step:
    name: str
    what: str
    cmd: list[str] | None = None        # внешний процесс
    env: dict = field(default_factory=dict)

    def show(self) -> str:
        if self.cmd is None:
            return "(выполняется внутри course.py)"
        env = " ".join(f"{k}={shlex.quote(str(v))}" for k, v in self.env.items())
        return (env + " " if env else "") + " ".join(shlex.quote(str(x)) for x in self.cmd)


def rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def paths(folder: Path) -> dict[str, Path]:
    b = folder / "build"
    return {k: b / v for k, v in {
        "train_tasks": "tasks_train.csv", "holdout": "holdout.csv",
        "synth": "synth_train.csv", "synth_rej": "synth_rejected.csv",
        "synth_final": "synth_final.csv", "synth_report": "synth_report.json",
        "ho_raw": "holdout_refs_raw.csv", "ho_rej": "holdout_rejected.csv",
        "ho_refs": "holdout_refs.csv", "ho_report": "holdout_report.json",
        "merged_csv": "train_plus_course.csv", "merged": "merged", "gguf": "gguf",
        "bench": "bench_results.json", "bench_dir": "bench", "score": "score_ref.json",
    }.items()} | {"build": b, "report": folder / "REPORT.md"}


def plan(folder: Path, a: argparse.Namespace) -> list[Step]:
    p, py = paths(folder), a.python
    teacher = ["--url", a.url, "--model", a.model, "--verify", "--workers", str(a.workers)]
    model_file = p["gguf"] / f"model-{a.quant}.gguf"
    bench_url = a.bench_url or f"http://127.0.0.1:{a.bench_port}"
    return [
        Step("validate", f"проверка пакета {rel(folder)}"),
        Step("split", f"отложить {a.holdout:.0%} задач по темам и языкам -> "
                      f"{rel(p['train_tasks'])}, {rel(p['holdout'])}"),
        Step("refs", "эталоны учителя для обучающей части",
             [py, "data/synth/gen_refs.py", "--tasks", rel(p["train_tasks"]), "--out", rel(p["synth"]),
              "--rejected", rel(p["synth_rej"]), "--final", rel(p["synth_final"]),
              "--report", rel(p["synth_report"]), *teacher]),
        Step("refs_holdout", "эталоны учителя для отложенной части (для score_ref)",
             [py, "data/synth/gen_refs.py", "--tasks", rel(p["holdout"]), "--out", rel(p["ho_raw"]),
              "--rejected", rel(p["ho_rej"]), "--final", rel(p["ho_refs"]),
              "--report", rel(p["ho_report"]), "--no-balance", "--near-dup", "1.01", *teacher]),
        Step("merge", "data/train.csv + принятые эталоны пакета",
             [py, "data/synth/merge_train.py", "--synth", rel(p["synth_final"]),
              "--out", rel(p["merged_csv"])]),
        Step("train", "LoRA, рецепт ho1 (нужен GPU, ~20–30 мин)",
             [py, "train/train_lora.py", "--train", rel(p["merged_csv"]), "--out", rel(p["merged"]),
              "--targets", HO1_TARGETS, "--epochs", str(a.epochs)]),
        Step("gguf", "слитая модель -> GGUF-кванты",
             [py, "scripts/build_gguf.py", rel(p["merged"]), "--out", rel(p["gguf"]),
              "--llama-cpp", a.llama_cpp, "--bin", a.llama_bin]),
        Step("bench", f"репетитор на {rel(model_file)} против отложенной части"
                      + ("" if a.bench_url else f" (сервис поднимается на :{a.bench_port})"),
             [py, "scripts/course.py", "run-bench", "--report-dir", rel(p["bench_dir"]), "--",
              "--url", bench_url, "--csv", rel(p["ho_refs"]), "--out", rel(p["bench"])],
             {} if a.bench_url else {"MODEL_PATH": rel(model_file), "PORT": a.bench_port}),
        Step("score", "близость к эталонам (chrF)",
             [py, "-m", "bench.score_ref", "--csv", rel(p["ho_refs"]), rel(p["bench"]),
              "--json", rel(p["score"])]),
        Step("report", f"отчёт {rel(p['build'] / 'REPORT.stub.md') if a.teacher == 'stub' else rel(p['report'])}"),
    ]


# ---------------------------------------------------------------- заглушка учителя


def course_stub(rows: list[dict]):
    """Заглушка учителя для задач пакета: проверка проводки без модели.

    Самопроверка получает верный ответ; на разбор — эталон подходящей строки train.csv
    (тот же язык, предмет и верность ответа), прошедший фильтры gen_refs для этой задачи.
    Тексты не про задачу — годятся только для проверки конвейера, не для обучения."""
    from stub_teacher import Stub  # noqa: PLC0415

    class CourseStub(Stub):
        def __init__(self):
            super().__init__()
            self.course = {r["task"]: r for r in rows}
            self.pool: dict[tuple, list[dict]] = defaultdict(list)
            hints: set[str] = set()
            for r in self.rows:  # эталоны train.csv часто шаблонны: берём разные подсказки
                if g._norm(r["ref_hints"]) not in hints:
                    hints.add(g._norm(r["ref_hints"]))
                    self.pool[(r["language"], r["subject"], r["is_correct"])].append(r)
            self.next: Counter = Counter()

        def solve(self, messages):
            m = re.search(r"Задача: (.*?)\nРеши", messages[-1]["content"], re.S)
            row = self.course.get(m.group(1)) if m else None
            if row is None:
                return super().solve(messages)
            return 200, json.dumps({"solution": "Решаю по формуле.", "answer": row["correct_answer"]},
                                   ensure_ascii=False)

        def reply(self, messages):
            m = re.search(r"Задача: (.*?)\nВерный ответ", messages[-1]["content"], re.S)
            row = self.course.get(m.group(1)) if m else None
            if row is None:
                return super().reply(messages)
            key = (row["language"], row["subject"], row["is_correct"])
            cands = self.pool[key]
            with self.lock:
                start = self.next[key]
                for j in range(len(cands)):
                    obj = json.loads(g.reference_json(cands[(start + j) % len(cands)]))
                    if g.validate(obj, row) is None:
                        self.next[key] = start + j + 1
                        return 200, json.dumps(obj, ensure_ascii=False)
            return 200, json.dumps({"diagnosis": "?", "hint_steps": ["?", "?"], "check_question": "?"})

    return CourseStub()


def start_stub(rows: list[dict]) -> tuple[str, object]:
    from stub_teacher import make_server  # noqa: PLC0415
    server = make_server(0, course_stub(rows))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions", server


# ---------------------------------------------------------------- выполнение


def wait_health(url: str, timeout: float) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=5) as r:
                if r.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(2)
    return False


def run_external(step: Step, a: argparse.Namespace) -> int:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
           **{k: str(v) for k, v in step.env.items()}}
    if step.name == "bench" and not a.bench_url:
        svc = subprocess.Popen(["bash", "scripts/run_native.sh"], cwd=ROOT, env=env)
        try:
            if not wait_health(f"http://127.0.0.1:{a.bench_port}", a.serve_timeout):
                print("сервис не поднялся: см. вывод run_native.sh", flush=True)
                return 1
            return subprocess.call(step.cmd, cwd=ROOT, env=env)
        finally:
            svc.terminate()
            try:
                svc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                svc.kill()
    return subprocess.call(step.cmd, cwd=ROOT, env=env)


def count_csv(path: Path) -> int:
    if not path.exists():
        return 0
    with open(path, encoding="utf-8") as fh:
        return sum(1 for _ in csv.DictReader(fh))


def write_report(folder: Path, a: argparse.Namespace, check: Check, done: list[str]) -> Path:
    course, p = load_course(folder), paths(folder)
    train_rows = g.read_csv(p["train_tasks"]) if p["train_tasks"].exists() else []
    hold_rows = g.read_csv(p["holdout"]) if p["holdout"].exists() else []
    lines = [f"# {course['title']} — отчёт сборки", "",
             f"Дата: {datetime.now():%Y-%m-%d %H:%M}. Пакет: `{rel(folder)}`, предмет: {course['subject']}, "
             f"языки: {', '.join(course['languages'])}. Учитель: `{a.model}` ({'заглушка' if a.teacher == 'stub' else a.url}).",
             "", f"Выполненные шаги: {', '.join(done) or '—'}.", "", "## Пакет", "",
             "| | значение |", "|---|---|"]
    s = check.stats
    lines += [f"| задач | {s.get('tasks', 0)} (ru {s.get('ru', 0)}, kk {s.get('kk', 0)}) |",
              f"| тем | {s.get('topics', 0)} |",
              f"| верных ответов ученика | {s.get('correct_student', 0)} |",
              f"| типов ошибок | {s.get('error_types', 0)} |",
              f"| обучающая часть / отложенная | {len(train_rows)} / {len(hold_rows)} |",
              f"| предупреждений валидатора | {len(check.warnings)} |", ""]
    if p["synth_report"].exists() or p["synth"].exists():
        lines += ["## Эталоны учителя", "",
                  f"- обучающая часть: принято {count_csv(p['synth'])}, отброшено {count_csv(p['synth_rej'])}, "
                  f"в итоговом наборе {count_csv(p['synth_final'])};",
                  f"- отложенная часть: эталонов {count_csv(p['ho_refs'])} из {len(hold_rows)};"]
        if p["merged_csv"].exists():
            lines.append(f"- обучающий файл `{rel(p['merged_csv'])}`: {count_csv(p['merged_csv'])} строк.")
        lines.append("")
    if p["bench"].exists():
        m = json.loads(p["bench"].read_text(encoding="utf-8")).get("metrics", {})
        lines += ["## Отложенная часть", "", "| метрика | значение |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in m.items() if not isinstance(v, (dict, list))]
        lines.append("")
    if p["score"].exists():
        sc = json.loads(p["score"].read_text(encoding="utf-8"))
        summary = sc.get("summary", sc) if isinstance(sc, dict) else {}
        flat = {k: v for k, v in summary.items() if isinstance(v, (int, float, str))}
        if flat:
            lines += ["## Близость к эталонам (chrF)", "", "| | значение |", "|---|---|"]
            lines += [f"| {k} | {v} |" for k, v in flat.items()]
            lines.append("")
    lines += ["## Источник", "", f"Автор пакета: {course['author']}."]
    src = course["source"]
    if isinstance(src, dict):
        lines += [f"- {u}" for u in src.get("repos", [])]
        if src.get("what"):
            lines.append(f"- что взято: {src['what']}")
        lines.append(f"- лицензия: {src.get('license')}")
    else:
        lines.append(f"- {src}")
    # прогон на заглушке не затирает настоящий отчёт пакета
    out = p["build"] / "REPORT.stub.md" if a.teacher == "stub" else p["report"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def cmd_build(a: argparse.Namespace) -> int:
    folder = Path(a.folder).resolve()
    course = load_course(folder)
    a.holdout = a.holdout if a.holdout is not None else course.get("holdout_share", 0.15)
    server = None
    _, rows = read_tasks(folder)
    if a.teacher == "stub" and a.run:
        a.url, server = start_stub(rows)
        a.model = "stub"
    steps = plan(folder, a)
    names = [s.name for s in steps]
    for x in (a.stop_before, a.start_at):
        if x and x not in names:
            raise SystemExit(f"нет шага {x!r}; шаги: {', '.join(names)}")
    lo = names.index(a.start_at) if a.start_at else 0
    hi = names.index(a.stop_before) if a.stop_before else len(steps)
    if a.stop_before and a.stop_before != "report":
        hi_steps = steps[lo:hi] + [steps[-1]]   # отчёт пишется и при остановке
    else:
        hi_steps = steps[lo:hi]
    mode = "выполнение" if a.run else "dry-run (только план; --run выполнит)"
    print(f"Пакет {rel(folder)} -> обновлённый репетитор. Режим: {mode}.")
    for i, s in enumerate(steps, 1):
        mark = "  " if s in hi_steps else "- "
        print(f"{mark}{i:>2}. {s.name:<13} {s.what}\n       $ {s.show()}")
    if a.stop_before:
        print(f"Остановка перед шагом «{a.stop_before}» (пропущенные помечены «-»).")
    if not a.run:
        return 0

    p, check, done = paths(folder), Check(), []
    try:
        for s in hi_steps:
            print(f"\n=== {s.name}: {s.what}", flush=True)
            if s.name == "validate":
                check = validate(folder, regen=not a.no_regen)
                for w in check.warnings[:10]:
                    print(f"  предупреждение: {w}")
                if not check.ok:
                    for e in check.errors[:30]:
                        print(f"  ошибка: {e}")
                    return 1
                print(f"  ок: {check.stats}")
            elif s.name == "split":
                tr, ho = split(rows, a.holdout, course.get("seed", 0))
                write_rows(p["train_tasks"], tr)
                write_rows(p["holdout"], ho)
                print(f"  обучающая часть {len(tr)}, отложенная {len(ho)}")
            elif s.name == "report":
                print(f"  {rel(write_report(folder, a, check, done))}")
            else:
                if s.name in ("refs", "refs_holdout") and a.fresh:
                    s.cmd = [*s.cmd, "--fresh"]
                rc = run_external(s, a)
                if rc != 0:
                    print(f"шаг {s.name} завершился с кодом {rc}")
                    write_report(folder, a, check, done)
                    return rc
            done.append(s.name)
    finally:
        if server is not None:
            server.shutdown()
    return 0


def cmd_validate(a: argparse.Namespace) -> int:
    c = validate(Path(a.folder), regen=not a.no_regen)
    for w in c.warnings:
        print(f"предупреждение: {w}")
    for e in c.errors:
        print(f"ошибка: {e}")
    print(("OK " if c.ok else "ОШИБКИ ") + json.dumps(c.stats, ensure_ascii=False))
    return 0 if c.ok else 1


def cmd_run_bench(a: argparse.Namespace, rest: list[str]) -> int:
    """bench.run_bench, но отчёты в папку пакета, а не в BENCH_REPORT.md проекта."""
    from bench import report, run_bench  # noqa: PLC0415
    d = (ROOT / a.report_dir) if not Path(a.report_dir).is_absolute() else Path(a.report_dir)
    d.mkdir(parents=True, exist_ok=True)
    report.LATEST, report.HISTORY = d / "BENCH_REPORT.md", d / "history"
    sys.argv = ["run_bench", *rest]
    run_bench.main()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    rest: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, rest = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="проверить пакет")
    v.add_argument("folder")
    v.add_argument("--no-regen", action="store_true", help="не сверять tasks.csv с генератором")
    b = sub.add_parser("build", help="план или выполнение цепочки")
    b.add_argument("folder")
    b.add_argument("--run", action="store_true", help="выполнить (без флага — только план)")
    b.add_argument("--dry-run", action="store_true", help="только план (по умолчанию)")
    b.add_argument("--stop-before", choices=STEPS)
    b.add_argument("--start-at", choices=STEPS)
    b.add_argument("--teacher", choices=["url", "stub"], default="url",
                   help="stub — заглушка учителя в процессе (проверка проводки без модели)")
    b.add_argument("--url", default=os.getenv("TEACHER_URL", "http://127.0.0.1:8090/v1/chat/completions"))
    b.add_argument("--model", default=os.getenv("TEACHER_MODEL", "teacher"))
    b.add_argument("--workers", type=int, default=2)
    b.add_argument("--fresh", action="store_true", help="gen_refs заново, без продолжения")
    b.add_argument("--holdout", type=float, default=None, help="доля отложенной части (из course)")
    b.add_argument("--epochs", type=float, default=2)
    b.add_argument("--quant", default="q4_0", help="квант для проверки на отложенной части")
    b.add_argument("--llama-cpp", default=os.getenv("LLAMA_CPP", "llama.cpp"))
    b.add_argument("--llama-bin", default=os.getenv("LLAMA_BIN_DIR", "."))
    b.add_argument("--bench-url", default="", help="уже запущенный сервис с новой моделью")
    b.add_argument("--bench-port", type=int, default=8077)
    b.add_argument("--serve-timeout", type=float, default=180)
    b.add_argument("--no-regen", action="store_true")
    b.add_argument("--python", default=os.getenv("PY", "python"))
    r = sub.add_parser("run-bench", help="bench.run_bench с отчётом в папку пакета")
    r.add_argument("--report-dir", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "validate":
        return cmd_validate(a)
    if a.cmd == "run-bench":
        return cmd_run_bench(a, rest)
    if a.dry_run:
        a.run = False
    return cmd_build(a)


if __name__ == "__main__":
    raise SystemExit(main())

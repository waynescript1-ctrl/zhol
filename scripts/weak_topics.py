"""Слабые темы по позаписным оценкам рубрики -> список тем генератора для следующего круга.

Вход — reports/rubric/<дата>_<A>_vs_<B>[_<тег>]_items.csv (пишет scripts/rubric_compare.py judge).
По умолчанию берётся самый свежий такой файл и все файлы той же пары и даты (разные выборки
одной ночи), записи с одинаковым id учитываются один раз.

Для каждой темы оценки считается по лучшей из двух версий (у какой средняя по всем записям выше):
  - взвешенная средняя оценка (kk-записи весят --kk-weight, по умолчанию 1.5: kk отстаёт),
    сжатая к общей средней с весом --prior записей (по умолчанию 3; у темы из 2 записей
    случайный разброс иначе перевешивает тему из 40), в выводе есть и сырая средняя;
  - взвешенное число записей с оценкой ниже --threshold (по умолчанию 50).
Темы упорядочиваются по --rank: mean (сжатая средняя по возрастанию), low (число низких по
убыванию) или both (по умолчанию: сумма двух мест). Затем каждая тема сопоставляется с темой генератора
data/synth/gen_tasks.py (тот же предмет; совпадение названия, иначе общие слова, иначе — первая ещё
не взятая тема того же предмета с честной пометкой), пока не наберётся N разных тем генератора.

Итог — data/synth/weak_topics.txt (имена функций генератора, перед каждой строка-комментарий с
обоснованием) для `python data/synth/gen_tasks.py --topics @data/synth/weak_topics.txt`.

    python scripts/weak_topics.py                       # последняя пара, 8 тем
    python scripts/weak_topics.py --items reports/rubric/X_items.csv -n 6 --threshold 40
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports" / "rubric"
GEN_TASKS = ROOT / "data" / "synth" / "gen_tasks.py"
OUT = ROOT / "data" / "synth" / "weak_topics.txt"
STOP = {"и", "в", "во", "по", "из", "для", "при", "с", "со", "на", "от", "до", "к", "о", "об", "между", "через"}


# ---------------------------------------------------------------- входные данные

def load_gen_topics(path: Path = GEN_TASKS) -> list[tuple[str, str, str]]:
    """[(имя функции, предмет, название)] из реестра TOPICS генератора."""
    spec = importlib.util.spec_from_file_location("gen_tasks_for_weak", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [(gen.__name__, subject, topic) for subject, _level, topic, gen in mod.TOPICS]


def pair_prefix(path: Path) -> str:
    """«<дата>_<A>_vs_<B>» из имени файла items (тег отбрасывается)."""
    m = re.match(r"^(.+?_vs_[^_]+)", path.name)
    return m.group(1) if m else path.name[: -len("_items.csv")]


def latest_items(reports: Path) -> list[Path]:
    files = sorted(reports.glob("*_items.csv"), key=lambda p: (p.stat().st_mtime, p.name))
    if not files:
        raise SystemExit(f"нет файлов *_items.csv в {reports}: сначала rubric_compare.py judge")
    prefix = pair_prefix(files[-1])
    return [p for p in files if pair_prefix(p) == prefix]


def read_items(paths: list[Path]) -> list[dict]:
    seen, out = set(), []
    for p in paths:
        with open(p, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                for k in ("score_a", "score_b"):
                    r[k] = float(r[k]) if r.get(k, "") not in ("", None) else None
                out.append(r)
    return out


# ---------------------------------------------------------------- слабые темы

def best_side(items: list[dict]) -> str:
    """'a' или 'b': у какой версии выше средняя по записям, где оценены обе (ничья -> b)."""
    both = [r for r in items if r["score_a"] is not None and r["score_b"] is not None]
    if not both:
        return "b" if any(r["score_b"] is not None for r in items) else "a"
    return "a" if sum(r["score_a"] for r in both) > sum(r["score_b"] for r in both) else "b"


def topic_stats(items: list[dict], kk_weight: float = 1.5, threshold: float = 50.0,
                prior: float = 3.0) -> tuple[str, list[dict]]:
    side = best_side(items)
    key = f"score_{side}"
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in items:
        if r[key] is not None:
            groups.setdefault((r.get("subject", ""), r["topic"]), []).append(r)
    scored = [r for rs in groups.values() for r in rs]
    wall = [kk_weight if r["lang"] == "kk" else 1.0 for r in scored]
    overall = sum(w * r[key] for w, r in zip(wall, scored)) / sum(wall) if scored else 0.0
    out = []
    for (subject, topic), rs in groups.items():
        w = [kk_weight if r["lang"] == "kk" else 1.0 for r in rs]
        sw = sum(w)
        out.append({"subject": subject, "topic": topic, "n": len(rs),
                    "n_kk": sum(r["lang"] == "kk" for r in rs),
                    "raw_mean": sum(wi * r[key] for wi, r in zip(w, rs)) / sw,
                    "mean": (sum(wi * r[key] for wi, r in zip(w, rs)) + prior * overall) / (sw + prior),
                    "low": sum(1 for r in rs if r[key] < threshold),
                    "low_w": sum(wi for wi, r in zip(w, rs) if r[key] < threshold)})
    return side, out


def rank(stats: list[dict], how: str = "both") -> list[dict]:
    by_mean = sorted(stats, key=lambda s: (s["mean"], -s["low_w"], s["topic"]))
    if how == "mean":
        return by_mean
    by_low = sorted(stats, key=lambda s: (-s["low_w"], s["mean"], s["topic"]))
    if how == "low":
        return by_low
    place_m = {id(s): i for i, s in enumerate(by_mean)}
    place_l = {id(s): i for i, s in enumerate(by_low)}
    return sorted(stats, key=lambda s: (place_m[id(s)] + place_l[id(s)], s["mean"], s["topic"]))


# ---------------------------------------------------------------- сопоставление с генератором

def stems(text: str) -> set[str]:
    words = re.findall(r"[a-zа-яёәіңғүұқөһ0-9]+", text.lower())
    return {w[:5] for w in words if w not in STOP}


def match_topic(subject: str, topic: str, gen: list[tuple[str, str, str]], taken: set[str]) -> tuple[str, str, str]:
    """(функция, название, пояснение). Сначала точное название, потом общие слова (тот же предмет
    в приоритете), потом первая не взятая тема того же предмета."""
    low = topic.strip().lower()
    for fn, _s, name in gen:
        if name.lower() == low:
            return fn, name, "есть в генераторе"
    st = stems(topic)
    best, best_key = None, (0, 0, 0)
    for k, (fn, s, name) in enumerate(gen):
        common = st & stems(name)
        if not common:
            continue
        key = (int(s == subject), len(common), -k)
        if key > best_key:
            best, best_key = (fn, name, common), key
    if best and best_key[0]:
        fn, name, common = best
        return fn, name, f"нет в генераторе; похожая по названию (общие основы: {', '.join(sorted(common))})"
    same = [(fn, name) for fn, s, name in gen if s == subject]
    free = [x for x in same if x[0] not in taken] or same
    if free:
        return free[0][0], free[0][1], ("нет в генераторе и похожих названий нет; взята тема того же предмета "
                                        "по порядку списка генератора — связь только по предмету")
    if best:
        fn, name, common = best
        return fn, name, (f"предмета «{subject}» в генераторе нет; похожая по названию из другого предмета "
                          f"(общие основы: {', '.join(sorted(common))})")
    return "", "", f"предмета «{subject}» в генераторе нет и похожих названий нет — пропущена"


def choose(ranked: list[dict], gen: list[tuple[str, str, str]], n: int) -> list[dict]:
    """До n разных тем генератора; у каждой — список тем оценки, которые к ней привели."""
    picked: dict[str, dict] = {}
    for s in ranked:
        fn, name, why = match_topic(s["subject"], s["topic"], gen, set(picked))
        if not fn:
            s["skipped"] = why
            continue
        if fn not in picked:
            if len(picked) >= n:
                continue
            picked[fn] = {"fn": fn, "name": name, "reasons": []}
        picked[fn]["reasons"].append({**s, "why": why})
    return list(picked.values())


def render(chosen: list[dict], side: str, names: tuple[str, str], sources: list[Path], args) -> str:
    lines = [f"# слабые темы по {', '.join(p.name for p in sources)}",
             f"# лучшая версия: {names[side == 'b']} ({'B' if side == 'b' else 'A'}); вес kk x{args.kk_weight}; "
             f"порог низкой оценки {args.threshold:g}; сжатие {args.prior:g}; порядок: {args.rank}",
             "# для: python data/synth/gen_tasks.py --topics @data/synth/weak_topics.txt"]
    for c in chosen:
        lines.append("")
        for r in c["reasons"]:
            lines.append(f"# {r['subject']} / {r['topic']}: средняя {r['raw_mean']:.1f} (сжатая {r['mean']:.1f}), ниже порога {r['low']} из "
                         f"{r['n']} (kk {r['n_kk']}) — {r['why']}")
        lines.append(c["fn"])
    return "\n".join(lines) + "\n"


def version_names(paths: list[Path]) -> tuple[str, str]:
    m = re.match(r"^\d{4}-\d{2}-\d{2}_(.+?)_vs_([^_]+)", paths[0].name)
    return (m.group(1), m.group(2)) if m else ("A", "B")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--items", type=Path, action="append",
                    help="файл *_items.csv (можно несколько); по умолчанию — последняя пара в --reports")
    ap.add_argument("--reports", type=Path, default=REPORTS)
    ap.add_argument("-n", type=int, default=8, help="сколько тем генератора выбрать")
    ap.add_argument("--threshold", type=float, default=50.0, help="оценка ниже порога считается низкой")
    ap.add_argument("--kk-weight", type=float, default=1.5)
    ap.add_argument("--prior", type=float, default=3.0, help="вес общей средней при сжатии средней темы; 0 — без сжатия")
    ap.add_argument("--rank", choices=("both", "mean", "low"), default="both")
    ap.add_argument("--gen-tasks", type=Path, default=GEN_TASKS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)

    paths = args.items or latest_items(args.reports)
    items = read_items(paths)
    if not items:
        raise SystemExit("в файлах нет записей")
    side, stats = topic_stats(items, args.kk_weight, args.threshold, args.prior)
    if not stats:
        raise SystemExit("нет оценённых записей")
    ranked = rank(stats, args.rank)
    gen = load_gen_topics(args.gen_tasks)
    chosen = choose(ranked, gen, args.n)
    text = render(chosen, side, version_names(paths), paths, args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    if len(chosen) < args.n:
        print(f"# выбрано {len(chosen)} тем из {args.n}: слабых тем оценки не хватило на разные темы генератора")
    for s in ranked:
        if s.get("skipped"):
            print(f"# пропущена {s['subject']} / {s['topic']}: {s['skipped']}")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

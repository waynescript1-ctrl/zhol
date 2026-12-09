"""Сквозная проверка gen_refs.py на заглушке учителя (без настоящей модели).

1. Берёт из train.csv 60 строк (ru и kk поровну), чьи эталоны сами проходят фильтры,
   стирает ref_* и пишет как файл задач во временную папку.
2. Поднимает stub_teacher на свободном порту.
3. Запускает gen_refs --verify с --limit 25, затем повторно — продолжение с места.
4. Сверяет: какие строки приняты и отброшены и по какой причине (в том числе
   самопроверкой учителя), нет ли дублей, формат выхода совпадает с train.csv,
   размышления учителя выключены, итоговый набор и отчёт записаны.

Запуск: python data/synth/check_pipeline.py
"""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_refs as g  # noqa: E402
from stub_teacher import Stub, make_server, mode_of, verify_wrong  # noqa: E402

EXPECT = {  # режим заглушки -> (принята ли строка, начало причины отказа)
    "good": (True, None),
    "leak": (False, "leak"),
    "wrong_lang": (False, "lang"),
    "leak_once": (True, None),
    "flaky": (True, None),
    "wrong_tone": (False, "style"),
}


def pick_rows(n_per_lang: int = 30) -> list[dict]:
    out, cnt = [], Counter()
    for r in g.read_csv(g.ROOT / "data" / "train.csv"):
        if cnt[r["language"]] >= n_per_lang:
            continue
        if g.validate(json.loads(g.reference_json(r)), r) is not None:
            continue
        # для режима утечки нужен ответ, которого нет в условии
        if not g.leaks_answer(f"x {r['correct_answer']} x", r["correct_answer"], r["task"]):
            continue
        cnt[r["language"]] += 1
        out.append(r)
    return out


def main() -> int:
    rows = pick_rows()
    tmp = Path(tempfile.mkdtemp(prefix="synth_check_"))
    tasks, out, rej = tmp / "tasks.csv", tmp / "synth_train.csv", tmp / "synth_rejected.csv"
    with open(tasks, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=g.COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({**r, "ref_diagnosis": "", "ref_hints": "", "ref_check": ""})

    stub = Stub()
    server = make_server(0, stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
    common = ["--tasks", str(tasks), "--out", str(out), "--rejected", str(rej),
              "--url", url, "--workers", "6", "--timeout", "10", "--verify",
              "--final", str(tmp / "synth_final.csv"), "--report", str(tmp / "synth_report.json")]

    g.main(common + ["--limit", "25"])
    first = len(g.read_csv(out)) + len(g.read_csv(rej))
    g.main(common)
    server.shutdown()

    acc, bad = g.read_csv(out), g.read_csv(rej)
    errors = []
    if first != 25:
        errors.append(f"после --limit 25 обработано {first}")
    ids = [r["id"] for r in acc] + [r["id"] for r in bad]
    if sorted(ids) != sorted(r["id"] for r in rows):
        errors.append("не все строки обработаны или есть дубли")
    with open(out, encoding="utf-8") as f:
        if next(csv.reader(f)) != g.COLUMNS:
            errors.append("заголовок выхода не совпадает с train.csv")

    src = {r["id"]: r for r in rows}
    def expect(i: str) -> tuple[bool, str | None]:
        return (False, "verify") if verify_wrong(i) else EXPECT[mode_of(i)]

    for r in acc:
        want_ok, _ = expect(r["id"])
        if not want_ok:
            errors.append(f"id {r['id']} ({mode_of(r['id'])}) принят, а не должен")
        if r["ref_hints"] != " | ".join(json.loads(g.reference_json(src[r["id"]]))["hint_steps"]):
            errors.append(f"id {r['id']}: шаги записаны не так, как в эталоне")
    for r in bad:
        want_ok, prefix = expect(r["id"])
        if want_ok or not r["reason"].startswith(prefix):
            errors.append(f"id {r['id']} ({mode_of(r['id'])}) отброшен: {r['reason']}")

    calls = Counter()
    for i, n in stub.calls.items():
        calls[(mode_of(i), n)] += 1
    print("\nрежим заглушки -> число вызовов на строку:", dict(sorted(calls.items())))
    for mode in ("leak", "wrong_lang", "wrong_tone"):
        if any(n != 3 for (m, n) in calls if m == mode):
            errors.append(f"{mode}: должно быть ровно 3 попытки")
    if any(n != 2 for (m, n) in calls if m == "leak_once"):
        errors.append("leak_once: должно быть 2 попытки")

    if any(b.get("chat_template_kwargs") != {"enable_thinking": False} for b in stub.bodies):
        errors.append("в запросах не выключены размышления учителя")
    if sorted(stub.verify_calls) != sorted(r["id"] for r in rows) or set(stub.verify_calls.values()) != {1}:
        errors.append("самопроверка: должна быть ровно одна на строку")
    if any(verify_wrong(i) for i in stub.calls):
        errors.append("после неудачной самопроверки разбор всё равно генерировался")
    report = json.loads((tmp / "synth_report.json").read_text(encoding="utf-8"))
    final = g.read_csv(tmp / "synth_final.csv")
    if report["final"] != len(final) or report["processed"] != len(rows):
        errors.append("отчёт не сходится с файлами")
    if Counter(r["language"] for r in final)["ru"] != Counter(r["language"] for r in final)["kk"]:
        errors.append("итоговый набор не сбалансирован по языкам")
    print("отчёт:", {k: report[k] for k in ("rejected_generation", "rejected_near_duplicate",
                                            "dropped_balance", "final", "final_by_language")})

    print("принято по режимам:", Counter(mode_of(r["id"]) for r in acc))
    print("причины отказа:", Counter(r["reason"] for r in bad))
    for m in ("leak", "wrong_lang", "wrong_tone"):
        ex = next((r for r in bad if mode_of(r["id"]) == m), None)
        if ex:
            print(f"  пример {m}: id {ex['id']} [{ex['language']}] {ex['reason']} :: {ex['raw'][:150]}")
    print(f"файлы: {tmp}")
    if errors:
        print("ОШИБКИ:\n  " + "\n  ".join(errors))
        return 1
    print("OK: конвейер и фильтры работают как ожидается")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

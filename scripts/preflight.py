"""Проверка перед показом: сервис отвечает, веб-интерфейс офлайн, цифры в документах сходятся.

  python scripts/preflight.py                      # против http://localhost:8000
  python scripts/preflight.py --url http://127.0.0.1:8080
  make preflight                                   # то же, URL=... для другого адреса

Шаги:
  1. GET /health -> {"status": "ok"};
  2. POST /tutor на русской записи: формат ТЗ, язык, время ответа;
  3. POST /tutor на казахской записи: то же;
  4. POST /class/check на трёх записях (если эндпоинта нет — шаг пропускается);
  5. web/*.html|js|css без внешних http(s)-ссылок (CDN, шрифты): интерфейс работает без сети;
  6. scripts/project_numbers.py --check — только для сведения, на итог не влияет.

Итог: «PREFLIGHT PASS N/N» и код 0, иначе «PREFLIGHT FAIL k/N» и код 1.
Только стандартная библиотека: скрипт работает и без pip install.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")

RU = {"id": "preflight-ru", "subject": "math", "language": "ru",
      "task": "Найдите f′(2), если f(x) = (5x − 1)^2.", "correct_answer": "90", "student_answer": "18"}
KK = {"id": "preflight-kk", "subject": "math", "language": "kk",
      "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?",
      "correct_answer": "13", "student_answer": "11"}
CLASS = [dict(RU, student="Айгерим"), dict(KK, student="Нурлан"),
         {"id": "preflight-3", "subject": "math", "language": "ru", "task": "Сколько будет 9·10?",
          "correct_answer": "90", "student_answer": "90", "student": "Иван"}]

# внешняя ссылка: http(s):// на любой хост, кроме локального
# пространства имён XML (SVG, XLink) — идентификаторы, браузер по ним ничего не загружает
EXTERNAL_URL = re.compile(r"https?://(?!localhost\b|127\.0\.0\.1\b|0\.0\.0\.0\b"
                          r"|www\.w3\.org/(?:2000/svg|1999/xlink|XML/1998/namespace)\b)[^\s\"'`)<>]+", re.I)


class Skip(Exception):
    pass


def request(url: str, body=None, timeout: float = 60.0) -> tuple[int, bytes, float]:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": "application/json"} if data else {})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), time.monotonic() - started
    except urllib.error.HTTPError as e:
        return e.code, e.read(), time.monotonic() - started


def check_health(base: str) -> str:
    status, body, dt = request(base + "/health", timeout=10)
    assert status == 200, f"HTTP {status}"
    assert json.loads(body).get("status") == "ok", body[:200]
    return f"{dt * 1000:.0f} мс"


def check_tutor(base: str, row: dict) -> str:
    status, body, dt = request(base + "/tutor", row)
    assert status == 200, f"HTTP {status}: {body[:200]!r}"
    data = json.loads(body)
    assert set(data) == {"diagnosis", "hint_steps", "check_question"}, f"поля: {sorted(data)}"
    assert isinstance(data["diagnosis"], str) and data["diagnosis"].strip(), "пустой diagnosis"
    steps = data["hint_steps"]
    assert isinstance(steps, list) and 2 <= len(steps) <= 4, f"шагов: {steps!r}"
    assert all(isinstance(s, str) and s.strip() for s in steps), "пустой шаг"
    assert str(data["check_question"]).strip().endswith("?"), "вопрос без «?»"
    text = " ".join([data["diagnosis"], *steps, data["check_question"]])
    kk = any(ch in KK_LETTERS for ch in text)
    assert kk == (row["language"] == "kk"), f"язык ответа не {row['language']}: {text[:120]}"
    assert row["correct_answer"] not in re.findall(r"\d+(?:[.,]\d+)?", text), "в ответе есть верный ответ"
    if dt > 30:
        raise AssertionError(f"ответ за {dt:.1f} с — больше 30 с")
    return f"{dt:.2f} с — {data['diagnosis'][:70]}"


def check_class(base: str) -> str:
    status, body, dt = request(base + "/class/check", CLASS, timeout=180)
    if status in (404, 405):
        raise Skip("эндпоинта /class/check нет")
    assert status == 200, f"HTTP {status}: {body[:200]!r}"
    data = json.loads(body)
    rows = data.get("rows") or []
    assert len(rows) == 3, f"записей в ответе: {len(rows)}"
    return f"{dt:.2f} с, 3 записи, сводка: {', '.join(sorted(data.get('summary', {}))[:4])}"


def check_web_offline(web: Path = ROOT / "web") -> str:
    files = sorted(p for p in web.rglob("*") if p.suffix.lower() in (".html", ".js", ".css"))
    assert files, f"нет файлов в {web}"
    found = []
    for p in files:
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for m in EXTERNAL_URL.finditer(line):
                found.append(f"{p.relative_to(ROOT).as_posix()}:{n}: {m.group(0)[:80]}")
    assert not found, "внешние ссылки:\n      " + "\n      ".join(found[:20])
    return f"{len(files)} файлов, внешних ссылок нет"


def project_numbers() -> str:
    script = ROOT / "scripts" / "project_numbers.py"
    if not script.exists():
        return "нет scripts/project_numbers.py"
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, str(script), "--check"], cwd=ROOT, capture_output=True, env=env,
                       text=True, encoding="utf-8", errors="replace", timeout=120)
    tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
    return ("сходятся" if r.returncode == 0 else f"расходятся (код {r.returncode})") + f": {tail[0][:100]}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:8000", help="адрес сервиса (по умолчанию %(default)s)")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows-консоль: кириллица без «?»
    except (AttributeError, ValueError):
        pass

    steps = [("GET /health", lambda: check_health(base)),
             ("POST /tutor ru", lambda: check_tutor(base, RU)),
             ("POST /tutor kk", lambda: check_tutor(base, KK)),
             ("POST /class/check", lambda: check_class(base)),
             ("web/ без сети", check_web_offline)]
    passed = total = 0
    print(f"preflight: {base}")
    for name, fn in steps:
        try:
            info = fn()
        except Skip as e:
            print(f"  SKIP {name}: {e}")
            continue
        except (AssertionError, urllib.error.URLError, OSError, ValueError) as e:
            total += 1
            msg = str(e) or type(e).__name__
            if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError):
                msg = f"нет соединения ({e.reason}); сервис запущен? make serve / make docker-run"
            print(f"  FAIL {name}: {msg}")
            continue
        total += 1
        passed += 1
        print(f"  ok   {name}: {info}")
    try:
        print(f"  info project_numbers --check: {project_numbers()}")
    except (OSError, subprocess.SubprocessError) as e:
        print(f"  info project_numbers --check: не запустился ({e})")

    ok = passed == total
    print(f"PREFLIGHT {'PASS' if ok else 'FAIL'} {passed}/{total}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

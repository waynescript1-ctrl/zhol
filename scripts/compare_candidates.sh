#!/usr/bin/env bash
# Сравнение двух версий модели (GGUF A и B) на задачах, которых не видела ни одна из них
# (data/eval/unseen_courses.csv, см. scripts/make_eval_set.py).
#
# По очереди для A и B: llama-server на GPU (-ngl 99, порт 8082) -> bench.run_bench на выборке
# (бэкенд llamacpp, как в образе: FEWSHOT_K=0) -> llama-server гасится. Затем bench.judge_local
# A против B через OpenAI-совместимый URL оценщика: абсолютные оценки по рубрике и слепое
# попарное сравнение; нули за JSON, утечку и язык (--strict-lang) ставит скрипт до оценщика.
# В конце — таблица: нули, средняя оценка ru/kk, доля побед B над A с 95% интервалом.
#
#   scripts/compare_candidates.sh --a models/f1.gguf --b models/f2.gguf \
#       --llama-server /path/to/llama-server [--judge-url http://127.0.0.1:8090/v1/chat/completions]
#   scripts/compare_candidates.sh --stub      # весь путь на заглушках, без моделей и GPU
#
# Параметры:
#   --a, --b PATH        GGUF-файлы версий (A — база)
#   --llama-server PATH  бинарник llama-server (или переменная LLAMA_SERVER)
#   --judge-url URL      оценщик, по умолчанию http://127.0.0.1:8090/v1/chat/completions
#   --judge-model NAME   имя модели в запросе к оценщику (по умолчанию local)
#   --csv PATH           выборка, по умолчанию data/eval/unseen_courses.csv
#   --out DIR            куда писать прогоны, по умолчанию models/compare, с --stub —
#                        models/compare_stub (models/ не в git)
#   --port N             порт llama-server, по умолчанию 8082
#   --limit N            только первые N задач (проверка пути)
#   --seed N             seed оценщика (порядок A/B, бутстрэп), по умолчанию 0
#   --stub               без моделей: вместо llama-server — заглушка на том же порту
#                        (A отвечает rule-бэкендом app.tutor, B — чуть конкретнее),
#                        оценщик — заглушка на порту 8099 (--stub-judge-port); проверяет
#                        запуск, бенч и сводку
#   LLAMA_EXTRA          дополнительные флаги llama-server
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

A="" B="" LLAMA_BIN="${LLAMA_SERVER:-}" JUDGE_URL="http://127.0.0.1:8090/v1/chat/completions"
JUDGE_MODEL="local" CSV="data/eval/unseen_courses.csv" OUT="" PORT=8082
LIMIT="" SEED=0 STUB=0 STUB_JUDGE_PORT=8099
LLAMA_WAIT="${LLAMA_WAIT:-180}"

while [ $# -gt 0 ]; do
  case "$1" in
    --a) A="$2"; shift 2 ;;
    --b) B="$2"; shift 2 ;;
    --llama-server) LLAMA_BIN="$2"; shift 2 ;;
    --judge-url) JUDGE_URL="$2"; shift 2 ;;
    --judge-model) JUDGE_MODEL="$2"; shift 2 ;;
    --csv) CSV="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --limit) LIMIT="$2"; shift 2 ;;
    --seed) SEED="$2"; shift 2 ;;
    --stub|--dry) STUB=1; shift ;;
    --stub-judge-port) STUB_JUDGE_PORT="$2"; shift 2 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) echo "неизвестный параметр: $1" >&2; exit 2 ;;
  esac
done

fail() { echo "ОШИБКА: $*" >&2; exit 1; }
# у заглушки своя папка: кэш оценщика из проверки пути не смешивается с настоящим прогоном
[ -n "${OUT}" ] || { [ "${STUB}" = 1 ] && OUT="models/compare_stub" || OUT="models/compare"; }

if [ -z "${PY:-}" ]; then
  for c in python3 python py; do
    if command -v "${c}" >/dev/null 2>&1 && "${c}" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
      PY="$(command -v "${c}")"; break
    fi
  done
fi
[ -n "${PY:-}" ] || fail "не найден Python 3.9+ (или PY=/путь/к/python)"
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1

[ -f "${CSV}" ] || fail "нет выборки ${CSV}: python scripts/make_eval_set.py"
mkdir -p "${OUT}"
STUB_PY="${OUT}/stub_server.py"
PIDS=()
cleanup() {
  trap - INT TERM EXIT
  for p in "${PIDS[@]:-}"; do [ -n "${p}" ] && kill "${p}" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM

health_ok() { "${PY}" -c "import sys,urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2)" "$1" >/dev/null 2>&1; }
port_busy() {   # 0 — на порту кто-то слушает
  "${PY}" -c "
import socket, sys
try:
    socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=1).close()
except OSError:
    sys.exit(1)" "$1"
}

if [ "${STUB}" = 1 ]; then
  # ---------------------------------------------------------------- заглушки
  cat > "${STUB_PY}" <<'PY'
"""Заглушка для scripts/compare_candidates.sh --stub (не модель, только проверка пути).

tutor: вместо llama-server, /health и /v1/chat/completions; вариант — содержимое файла -m
  (A — ответ rule-бэкенда app.tutor, B — диагноз с ответом ученика и три шага).
judge: вместо оценщика; rubric_score — оценка по числу шагов и конкретике диагноза,
  pair_choice — побеждает ответ с большим числом шагов, иначе ничья.
"""
import json, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

role = sys.argv[1]
args = sys.argv[2:]
port = int(args[args.index("--port") + 1])
variant = "A"
if "-m" in args:
    variant = open(args[args.index("-m") + 1], encoding="utf-8").read().strip() or "A"


def field(text, name):
    m = re.search(rf"^{name}: (.*)$", text, re.M)
    return m.group(1).strip() if m else ""


def tutor_reply(messages):
    from app.tutor import RuleBackend
    user = messages[-1]["content"]
    row = {"language": field(user, "Язык"), "subject": field(user, "Предмет"), "task": field(user, "Задача"),
           "correct_answer": field(user, "Верный ответ"), "student_answer": field(user, "Ответ ученика")}
    base = json.loads(RuleBackend().generate(row, []))
    if variant == "A":
        return base
    kk = row["language"] == "kk"
    st = row["student_answer"]
    if "дұрыс." in base["diagnosis"] or "верный." in base["diagnosis"]:
        base["diagnosis"] = (f"Жауабың {st} дұрыс: есептің шартындағы шамалар дұрыс қолданылған." if kk
                             else f"Ответ {st} верный: величины из условия использованы правильно.")
        return base
    base["diagnosis"] = (f"Жауабың {st} дұрыс емес: өлшем бірліктерін немесе формуланы тексер." if kk
                         else f"Ответ {st} неверный: проверь единицы измерения и формулу.")
    base["hint_steps"].append("Шаманы бірліктерімен қайта есепте." if kk
                              else "Пересчитай величину вместе с единицами измерения.")
    return base


def judge_reply(name, messages):
    user = messages[-1]["content"]
    if name == "rubric_score":
        ans = json.loads(user.split("Ответ репетитора:\n", 1)[1])
        steps = len(ans.get("hint_steps") or [])
        st = field(user, "Ответ ученика")
        diag = 80 if st and st in str(ans.get("diagnosis")) else 50
        return {"rationale": "заглушка", "leak": False, "diagnosis": diag,
                "path": min(100, 40 + 15 * steps), "check": 60}
    a_part, b_part = user.split("Ответ A:\n", 1)[1].split("\n\nОтвет B:\n", 1)
    na, nb = (len(json.loads(x).get("hint_steps") or []) for x in (a_part, b_part))
    return {"rationale": "заглушка", "winner": "A" if na > nb else "B" if nb > na else "tie"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        self._send(200, b'{"status":"ok"}')

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        name = (body.get("response_format", {}).get("json_schema") or {}).get("name", "")
        out = tutor_reply(body["messages"]) if role == "tutor" else judge_reply(name, body["messages"])
        content = json.dumps(out, ensure_ascii=False)
        self._send(200, json.dumps({"choices": [{"message": {"role": "assistant", "content": content}}]},
                                   ensure_ascii=False).encode("utf-8"))


ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
PY
  printf 'A' > "${OUT}/stub_A.gguf"
  printf 'B' > "${OUT}/stub_B.gguf"
  A="${OUT}/stub_A.gguf"; B="${OUT}/stub_B.gguf"
  JUDGE_URL="http://127.0.0.1:${STUB_JUDGE_PORT}/v1/chat/completions"; JUDGE_MODEL="stub"
  port_busy "${STUB_JUDGE_PORT}" && fail "порт ${STUB_JUDGE_PORT} занят"
  PYTHONPATH="${ROOT}" "${PY}" "${STUB_PY}" judge --port "${STUB_JUDGE_PORT}" &
  PIDS+=($!)
else
  [ -n "${A}" ] && [ -n "${B}" ] || fail "нужны --a и --b (GGUF), или --stub"
  [ -f "${A}" ] || fail "нет файла ${A}"
  [ -f "${B}" ] || fail "нет файла ${B}"
  if [ -z "${LLAMA_BIN}" ]; then
    LLAMA_BIN="$(command -v llama-server 2>/dev/null || command -v llama-server.exe 2>/dev/null || true)"
  fi
  [ -n "${LLAMA_BIN}" ] && [ -x "${LLAMA_BIN}" ] || fail "не найден llama-server: --llama-server /путь/к/llama-server"
fi

# ---------------------------------------------------------------- прогоны A и B
run_candidate() {   # имя, путь к GGUF
  local name="$1" gguf="$2" dir="${OUT}/$1" pid
  mkdir -p "${dir}"
  port_busy "${PORT}" && fail "порт ${PORT} уже занят: погасите старый llama-server"
  echo "== ${name}: $(basename "${gguf}") на порту ${PORT}"
  if [ "${STUB}" = 1 ]; then
    PYTHONPATH="${ROOT}" "${PY}" "${STUB_PY}" tutor -m "${gguf}" --port "${PORT}" -ngl 99 &
  else
    # shellcheck disable=SC2086 — LLAMA_EXTRA намеренно разбивается на слова
    "${LLAMA_BIN}" -m "${gguf}" --host 127.0.0.1 --port "${PORT}" -ngl 99 -c "${LLAMA_CTX:-2048}" \
      -np 1 --log-disable ${LLAMA_EXTRA:-} > "${dir}/llama-server.log" 2>&1 &
  fi
  pid=$!
  PIDS+=("${pid}")
  local ready=0
  for _ in $(seq 1 "${LLAMA_WAIT}"); do
    kill -0 "${pid}" 2>/dev/null || fail "llama-server завершился при загрузке ${gguf} (лог: ${dir}/llama-server.log)"
    if health_ok "http://127.0.0.1:${PORT}/health"; then ready=1; break; fi
    sleep 1
  done
  [ "${ready}" = 1 ] || fail "llama-server не ответил за ${LLAMA_WAIT} с"

  # как в образе: бэкенд llamacpp, без примеров в промпте; отчёт run_bench — в папку прогона
  TUTOR_BACKEND=llamacpp LLAMA_URL="http://127.0.0.1:${PORT}" FEWSHOT_K=0 \
    "${PY}" - "${CSV}" "${dir}" "${LIMIT}" <<'PY'
import sys
from pathlib import Path
from bench import report, run_bench
csv_path, out_dir, limit = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
report.LATEST = out_dir / "BENCH_REPORT.md"
report.HISTORY = out_dir / "reports"
sys.argv = ["run_bench", "--csv", csv_path, "--out", str(out_dir / "bench_results.json"), "--examples", "0"]
if limit:
    sys.argv += ["--limit", limit]
run_bench.main()
PY
  kill "${pid}" 2>/dev/null || true
  wait "${pid}" 2>/dev/null || true
  for _ in $(seq 1 30); do port_busy "${PORT}" || break; sleep 1; done
}

run_candidate A "${A}"
run_candidate B "${B}"

# ---------------------------------------------------------------- оценщик и сводка
health_ok "${JUDGE_URL%/v1/chat/completions}/health" || \
  echo "ВНИМАНИЕ: ${JUDGE_URL%/v1/chat/completions}/health не отвечает; оценщик может быть не запущен" >&2
JUDGE_ARGS=(--csv "${CSV}" --runs "A=${OUT}/A/bench_results.json" "B=${OUT}/B/bench_results.json"
            --url "${JUDGE_URL}" --model "${JUDGE_MODEL}" --seed "${SEED}" --strict-lang
            --out "${OUT}/judge.json")
[ -n "${LIMIT}" ] && JUDGE_ARGS+=(--limit "${LIMIT}")
echo "== оценщик: ${JUDGE_URL}"
"${PY}" -m bench.judge_local "${JUDGE_ARGS[@]}" > "${OUT}/judge.log"

"${PY}" - "${OUT}/judge.json" "${OUT}/A/bench_results.json" "${OUT}/B/bench_results.json" "${SEED}" <<'PY'
import json, random, sys
judge = json.load(open(sys.argv[1], encoding="utf-8"))
bench = {n: json.load(open(p, encoding="utf-8"))["metrics"] for n, p in zip("AB", sys.argv[2:4])}
seed = int(sys.argv[4])
s = judge["summary"]
f = lambda v, fmt="{:.1f}": "—" if v is None else fmt.format(v)
print()
print(f"Выборка: {judge['meta']['csv']}, задач {judge['meta']['records']}, оценщик {judge['meta']['url']}")
print()
print("| версия | нули: утечка | язык | JSON | время | утечка (оценщик) | оценка ru | оценка kk | всего | ошибок оценщика |")
print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for n in "AB":
    r = s["runs"][n]
    z = r["zero_reasons"]
    print(f"| {n} | {z.get('leak', 0)} | {z.get('lang', 0)} | {z.get('json', 0)} | {z.get('time', 0)} | "
          f"{z.get('leak_judge', 0)} | {f(r['score']['ru'])} | {f(r['score']['kk'])} | {f(r['score']['all'])} | "
          f"{r['errors']} |")
print()
print("| версия | JSON ок | утечки (run_bench) | язык ок (run_bench) | запасные ответы | время сред./p95, с |")
print("|---|---:|---:|---:|---:|---|")
for n in "AB":
    m = bench[n]
    print(f"| {n} | {m['json_ok']:.0%} | {m['leak']:.0%} | {m['lang_ok']:.0%} | {m['fallback']:.0%} | "
          f"{m['latency_avg_s']:.2f} / {m['latency_p95_s']:.2f} |")

# доля побед B над A: победа 1, ничья 0,5, поражение 0; 95% бутстрэп по записям
pairs = [p for p in judge["pairwise"] if p.get("winner")]
pts = [1.0 if p["winner"] == "B" else 0.5 if p["winner"] == "tie" else 0.0 for p in pairs]
wins_b = sum(p["winner"] == "B" for p in pairs)
wins_a = sum(p["winner"] == "A" for p in pairs)
ties = len(pairs) - wins_a - wins_b
ci = None
if pts:
    rng = random.Random(seed)
    n = len(pts)
    means = sorted(sum(pts[rng.randrange(n)] for _ in range(n)) / n for _ in range(2000))
    ci = (means[int(0.025 * 1999)], means[int(round(0.975 * 1999))])
c = s["comparisons"][0] if s["comparisons"] else None
print()
print("| попарно, вслепую | пар | победы B | победы A | ничьи | доля B (ничья = ½) [95% ДИ] | Δ оценки B−A всего [95% ДИ] | Δ ru | Δ kk |")
print("|---|---:|---:|---:|---:|---|---|---|---|")
def d(g):
    if not c or not c["ci95"][g]:
        return "—"
    lo, hi = c["ci95"][g]
    return f"{c['diff'][g]:+.1f} [{lo:+.1f}; {hi:+.1f}]"
share = f"{sum(pts) / len(pts):.0%} [{ci[0]:.0%}; {ci[1]:.0%}]" if pts else "—"
print(f"| B против A | {len(pairs)} | {wins_b} | {wins_a} | {ties} | {share} | {d('all')} | {d('ru')} | {d('kk')} |")
print()
if ci and ci[0] > 0.5:
    print("Вывод: B лучше A на этой выборке (интервал доли побед выше 50%).")
elif ci and ci[1] < 0.5:
    print("Вывод: A лучше B на этой выборке (интервал доли побед ниже 50%).")
else:
    print("Вывод: на этой выборке версии не различаются (интервал включает 50%).")
PY
echo
echo "Файлы: ${OUT}/A, ${OUT}/B (bench_results.json, BENCH_REPORT.md), ${OUT}/judge.json, ${OUT}/judge.log"

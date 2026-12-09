#!/usr/bin/env bash
# Продолжение ночного конвейера: стартует, когда завершился scripts/night_loop.sh, и держит GPU занятым до утра:
#   1) круг 2 учителя: слабые темы (reports/rubric/*_items.csv + data/synth/weak_topics_kk.txt) -> задачи -> эталоны учителя
#   2) чистка audit_synth, объединение синтетики: круг 1 + круг 2 + data/extra/extra_train.csv (если колонки совпали)
#   3) остановка учителя, F3 по scripts/final_recipe.py (--format compact, доля синтетики 0,3) -> GGUF
#   4) ответы F3 на той же выборке set_main.csv, учитель поднят заново, оценщик: F2 против F3 и F1 против F3
#   5) пока не наступит 09:30 по часам машины (Астана, это 07:30 МСК): ещё проход круга 2 с другим seed и F3b
#      (доля 0,4); учитель остаётся поднятым на 8090.
# Ошибка шага пишется в журнал, конвейер переходит к следующему шагу (стоп только по времени) — GPU не простаивает.
#
#   scripts/night_queue.sh --dry-run --start-now   # план и проверка путей, ничего не запускает
#   scripts/night_queue.sh                         # ждать конца night_loop.sh (до 8 ч), затем всё по порядку
#
# Параметры:
#   --s DIR          рабочая папка (по умолчанию $NIGHT_S или scratchpad сессии — как в night_loop.sh)
#   --start-now      не ждать night_loop.sh
#   --wait-max SEC   сколько ждать night_loop.sh, по умолчанию 28800 (8 ч)
#   --seed N         seed порядка A/B у оценщика, по умолчанию 0 (как в night_loop.sh)
#   --stop-at HHMM   время остановки по часам машины, по умолчанию 0930
#   --dry-run
# Переменная MIN_PASS_MIN (по умолчанию 150): новый дополнительный проход не начинается, если до остановки меньше минут.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

S="${NIGHT_S:-C:/Users/wayne/AppData/Local/Temp/claude/667c24a2b1db77ec/d780e831-0c92-4246-b69b-92d81b6373ca/scratchpad}"
DRY=0 START_NOW=0 WAIT_MAX=28800 SEED=0 STOP_AT="0930"
MIN_PASS_MIN="${MIN_PASS_MIN:-150}"
while [ $# -gt 0 ]; do
  case "$1" in
    --s) S="$2"; shift 2 ;;
    --start-now) START_NOW=1; shift ;;
    --wait-max) WAIT_MAX="$2"; shift 2 ;;
    --seed) SEED="$2"; shift 2 ;;
    --stop-at) STOP_AT="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,21p' "$0"; exit 0 ;;
    *) echo "неизвестный параметр: $1" >&2; exit 2 ;;
  esac
done

# ---------------------------------------------------------------- пути (как в night_loop.sh)
LOG="${S}/night_queue.log"
LOOP_LOG="${S}/night_loop.log"
NIGHT="${S}/night"
TVPY="${TVPY:-${S}/tvenv/Scripts/python.exe}"
PY="${PY:-python}"
LLAMA_BIN="${S}/llamacuda/bin"
LLAMA_SERVER="${LLAMA_BIN}/llama-server.exe"
LLAMA_CPP="${S}/llama.cpp"
TEACHER_GGUF="$(ls "${S}"/teacher/*.gguf 2>/dev/null | head -1 || true)"
TEACHER_PORT=8090
TEACHER_ARGS=(--jinja -np 2 -c 16384 -ngl 99 --n-cpu-moe 22 -t 8 --host 127.0.0.1 --port "${TEACHER_PORT}")
JUDGE_URL="http://127.0.0.1:${TEACHER_PORT}/v1/chat/completions"
F1_GGUF="${S}/f1build/model-q4_0.gguf"
F2_GGUF="${S}/f2/gguf/model-q4_0.gguf"
SET_MAIN="${NIGHT}/set_main.csv"
CACHE="${NIGHT}/judge_cache.jsonl"
GEN_PORT=8082
SYNTH_R1="${NIGHT}/synth_clean.csv"                    # круг 1 после чистки (night_loop); нет — сырой финал
SYNTH_R1_RAW="${ROOT}/data/synth/synth_final.csv"
EXTRA="${ROOT}/data/extra/extra_train.csv"
WEAK_KK="${ROOT}/data/synth/weak_topics_kk.txt"
WEAK_R2="${ROOT}/data/synth/weak_topics_r2.txt"
SYNTH_ALL="${NIGHT}/synth_all.csv"
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1

STEP="start"

log() {
  local line
  line="$(date '+%Y-%m-%d %H:%M:%S') [${STEP}] $*"
  echo "${line}"
  [ "${DRY}" = 1 ] || { mkdir -p "$(dirname "${LOG}")"; echo "${line}" >> "${LOG}"; }
}

err() { log "ERROR: $*"; }

# ---------------------------------------------------------------- процессы Windows (как в night_loop.sh)
win_pids() {
  powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='$1'\" | Where-Object { \$_.CommandLine -like '*$2*' } | ForEach-Object { \$_.ProcessId }" 2>/dev/null | tr -d '\r' | grep -E '^[0-9]+$' || true
}
loop_pids() { { win_pids bash.exe night_loop.sh; win_pids sh.exe night_loop.sh; } | grep -v "^$$\$" || true; }
port_busy() {
  "${PY}" -c "
import socket, sys
try:
    socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=1).close()
except OSError:
    sys.exit(1)" "$1"
}
health_ok() { "${PY}" -c "import sys,urllib.request; urllib.request.urlopen(sys.argv[1], timeout=3)" "$1" >/dev/null 2>&1; }

stop_teacher() {
  local pids p
  pids="$(win_pids llama-server.exe "--port ${TEACHER_PORT}")"
  [ -n "${pids}" ] || { log "учитель на ${TEACHER_PORT} не запущен — останавливать нечего"; return 0; }
  for p in ${pids}; do log "останавливаю учителя PID ${p}"; taskkill //PID "${p}" //F >/dev/null; done
  for _ in $(seq 1 60); do port_busy "${TEACHER_PORT}" || break; sleep 1; done
  if port_busy "${TEACHER_PORT}"; then err "порт ${TEACHER_PORT} всё ещё занят после остановки"; return 1; fi
  sleep 10
  log "учитель остановлен; VRAM: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null | tr -d '\r' || echo '?')"
}

start_teacher() {
  local args out err_f pid i
  out="${S}/teacher_server_night.out"; err_f="${S}/teacher_server_night.log"
  args="$(printf "'%s'," "-m" "${TEACHER_GGUF}" "${TEACHER_ARGS[@]}")"; args="${args%,}"
  # powershell в подстановке ждёт закрытия канала дочерним процессом — PID пишем в файл и не ждём
  powershell.exe -NoProfile -Command "(Start-Process -FilePath '${LLAMA_SERVER}' -ArgumentList ${args} -WindowStyle Hidden -RedirectStandardOutput '${out}' -RedirectStandardError '${err_f}' -PassThru).Id" > "${S}/teacher_pid.txt" 2>/dev/null &
  for _ in $(seq 1 20); do [ -s "${S}/teacher_pid.txt" ] && break; sleep 1; done
  pid="$(tr -d '\r\n ' < "${S}/teacher_pid.txt" 2>/dev/null)"
  log "учитель запущен (Start-Process ${pid}): ${LLAMA_SERVER} -m ${TEACHER_GGUF} ${TEACHER_ARGS[*]} (лог ${err_f})"
  for i in $(seq 1 600); do
    health_ok "http://127.0.0.1:${TEACHER_PORT}/health" && { log "учитель отвечает на /health"; return 0; }
    if [ $((i % 15)) = 0 ] && [ -z "$(win_pids llama-server.exe "--port ${TEACHER_PORT}")" ]; then
      log "учитель завершился при загрузке (лог ${err_f})"; return 1
    fi
    sleep 1
  done
  log "учитель не ответил за 600 с"; return 1
}

ensure_teacher() {   # учитель должен отвечать; иначе поднять
  if health_ok "http://127.0.0.1:${TEACHER_PORT}/health"; then return 0; fi
  if [ -n "$(win_pids llama-server.exe "--port ${TEACHER_PORT}")" ]; then
    log "учитель запущен, ждём /health"
    for _ in $(seq 1 300); do health_ok "http://127.0.0.1:${TEACHER_PORT}/health" && return 0; sleep 2; done
    err "учитель не отвечает"; return 1
  fi
  start_teacher
}

# ---------------------------------------------------------------- время (часы машины)
now_hm() { date +%H%M; }
deadline_epoch() {   # ближайшие STOP_AT по часам машины
  local hh="${STOP_AT:0:2}" mm="${STOP_AT:2:2}" t
  t="$(date -d "today ${hh}:${mm}" +%s)"
  [ "${t}" -gt "$(date +%s)" ] || t="$(date -d "tomorrow ${hh}:${mm}" +%s)"
  echo "${t}"
}
minutes_left() { echo $(( (DEADLINE - $(date +%s)) / 60 )); }

# ---------------------------------------------------------------- шаги
run_logged() {   # файл лога, команда...; 0 — успех; ошибка не завершает конвейер
  local f="$1"; shift
  log "\$ $* > ${f}"
  if ! "$@" > "${f}" 2>&1; then
    tail -5 "${f}" | sed 's/^/    /' >> "${LOG}"
    err "команда не прошла, лог ${f}"
    return 1
  fi
}

gen() {   # имя, gguf, выборка, папка ответов; формат ответа compact задаёт переменная TUTOR_OUTPUT снаружи
  local name="$1" gguf="$2" set="$3" dir="$4"
  [ -f "${gguf}" ] || { err "нет ${gguf}"; return 1; }
  mkdir -p "${dir}"
  run_logged "${dir}/${name}.gen.log" "${PY}" scripts/rubric_compare.py gen --gguf "${gguf}" --name "${name}" \
    --csv "${set}" --dir "${dir}" --llama-server "${LLAMA_SERVER}" --port "${GEN_PORT}" || return 1
  "${PY}" - "${dir}/${name}/bench_results.json" <<'PY' | while read -r l; do log "${name}: ${l}"; done
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))["metrics"]
print(f"JSON {m['json_ok']:.0%}, утечки {m['leak']:.0%}, язык {m['lang_ok']:.0%}, запасные {m['fallback']:.0%}, "
      f"время {m['latency_avg_s']:.2f} с")
PY
}

judge() {   # A=имя=путь, B=имя=путь, тег, замечания...
  local a="$1" b="$2" tag="$3"; shift 3
  local notes=() n rc
  for n in "$@"; do notes+=(--note "${n}"); done
  [ -f "${a#*=}" ] || { err "judge ${tag}: нет ${a#*=}"; return 1; }
  [ -f "${b#*=}" ] || { err "judge ${tag}: нет ${b#*=}"; return 1; }
  log "оценщик: ${a%%=*} против ${b%%=*} на $(basename "${SET_MAIN}")"
  "${PY}" scripts/rubric_compare.py judge --csv "${SET_MAIN}" --a "${a}" --b "${b}" --url "${JUDGE_URL}" \
    --seed "${SEED}" --cache "${CACHE}" --tag "${tag}" "${notes[@]}" > "${NIGHT}/judge_${tag}.log" 2>&1
  rc=$?
  grep -E '^\*\*Вывод|^Итог:|^ {6}' "${NIGHT}/judge_${tag}.log" | while read -r l; do log "${l}"; done || true
  [ "${rc}" = 0 ] || { err "rubric_compare judge код ${rc} (лог ${NIGHT}/judge_${tag}.log)"; return 1; }
}

recipe() {   # рабочая папка, csv синтетики, доля, шаг, лог
  local w="$1" csv="$2" share="$3" step="$4" lf="$5"
  run_logged "${lf}" "${TVPY}" scripts/final_recipe.py "${step}" --format compact --work "${w}" --synth-csv "${csv}" \
    --synth-share "${share}" --require-synth --llama-cpp "${LLAMA_CPP}" --bin "${LLAMA_BIN}" --threads 8
}

build_topics() {   # слабые темы по оценкам + kk-список -> один файл без дублей
  mkdir -p "${NIGHT}"
  run_logged "${NIGHT}/weak_topics.log" "${PY}" scripts/weak_topics.py --out "${NIGHT}/weak_topics_auto.txt" || \
    log "слабые темы по оценкам не посчитаны — беру только ${WEAK_KK}"
  "${PY}" - "${WEAK_R2}" "${NIGHT}/weak_topics_auto.txt" "${WEAK_KK}" <<'PY' || return 1
import sys
from pathlib import Path
out, seen, res = Path(sys.argv[1]), set(), []
for src in sys.argv[2:]:
    p = Path(src)
    if not p.exists():
        print(f"нет {src}, пропуск")
        continue
    for line in p.read_text(encoding="utf-8").splitlines():
        t = line.strip()
        if not t or t.startswith("#") or t.lower() in seen:
            continue
        seen.add(t.lower()); res.append(t)
out.write_text("\n".join(res) + "\n", encoding="utf-8")
print(f"тем: {len(res)} -> {out}")
PY
  [ -s "${WEAK_R2}" ]
}

distill_round() {   # суффикс, seed, id-start -> $NIGHT/synth_clean_<суффикс>.csv
  local suf="$1" seed="$2" ids="$3" d="data/synth"
  ensure_teacher || { err "нет учителя — круг ${suf} пропущен"; return 1; }
  run_logged "${NIGHT}/tasks_${suf}.log" "${PY}" data/synth/gen_tasks.py --topics "@data/synth/weak_topics_r2.txt" \
    --out "${d}/tasks_${suf}.csv" --seed "${seed}" --id-start "${ids}" || return 1
  run_logged "${NIGHT}/refs_${suf}.log" "${PY}" data/synth/gen_refs.py --tasks "${d}/tasks_${suf}.csv" --prompt v2 \
    --audit-filter --kk-max-len p75 --verify --workers 2 --out "${d}/synth_train_${suf}.csv" \
    --rejected "${d}/synth_rejected_${suf}.csv" --final "${d}/synth_final_${suf}.csv" \
    --report "${d}/synth_report_${suf}.json" || { err "gen_refs ${suf} не завершён — беру то, что успело записаться"; }
  [ -s "${d}/synth_final_${suf}.csv" ] || { err "нет ${d}/synth_final_${suf}.csv"; return 1; }
  log "круг ${suf}: строк $(( $(wc -l < "${d}/synth_final_${suf}.csv") - 1 )) в synth_final_${suf}.csv"
  if "${PY}" data/synth/audit_synth.py --synth "${d}/synth_final_${suf}.csv" --write-clean "${NIGHT}/synth_clean_${suf}.csv" \
      > "${NIGHT}/audit_${suf}.log" 2>&1; then
    log "круг ${suf} очищен: строк $(( $(wc -l < "${NIGHT}/synth_clean_${suf}.csv") - 1 ))"
  else
    log "чистка круга ${suf} не удалась (${NIGHT}/audit_${suf}.log), беру неочищенный"
    cp "${d}/synth_final_${suf}.csv" "${NIGHT}/synth_clean_${suf}.csv"
  fi
}

merge_synth() {   # выход, входы... -> объединение без дублей по (task, student_answer, language)
  local out="$1"; shift
  "${PY}" - "${out}" "$@" <<'PY'
import csv, sys
from pathlib import Path
csv.field_size_limit(1 << 24)
out, srcs = Path(sys.argv[1]), sys.argv[2:]
header, rows, seen = None, [], set()
for s in srcs:
    p = Path(s)
    if not p.is_file():
        print(f"SKIP {s}: файла нет"); continue
    with open(p, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        cols = rd.fieldnames or []
        if header is None:
            header = cols
        elif set(cols) != set(header):
            print(f"SKIP {s}: колонки не совпадают (нет {sorted(set(header) - set(cols))}, лишние {sorted(set(cols) - set(header))})")
            continue
        n = 0
        for r in rd:
            k = (r.get("task", ""), r.get("student_answer", ""), r.get("language", ""))
            if k in seen:
                continue
            seen.add(k); rows.append(r); n += 1
        print(f"OK {s}: +{n} строк")
if header is None or not rows:
    print("ПУСТО: объединять нечего"); sys.exit(1)
out.parent.mkdir(parents=True, exist_ok=True)
with open(out, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=header); w.writeheader(); w.writerows(rows)
print(f"ИТОГО {len(rows)} строк -> {out}")
PY
}

build_all() {   # суффиксы кругов... -> $SYNTH_ALL
  local srcs=() suf r1="${SYNTH_R1}"
  [ -s "${r1}" ] || { log "нет ${r1} — беру сырой финал круга 1"; r1="${SYNTH_R1_RAW}"; }
  srcs+=("${r1}")
  for suf in "$@"; do [ -s "${NIGHT}/synth_clean_${suf}.csv" ] && srcs+=("${NIGHT}/synth_clean_${suf}.csv"); done
  if [ -f "${EXTRA}" ]; then srcs+=("${EXTRA}"); else log "нет ${EXTRA} — без внешней синтетики"; fi
  merge_synth "${SYNTH_ALL}" "${srcs[@]}" > "${NIGHT}/merge_all.log" 2>&1 || { err "объединение не удалось (${NIGHT}/merge_all.log)"; return 1; }
  while read -r l; do log "${l}"; done < "${NIGHT}/merge_all.log"
}

train_f() {   # имя версии (F3), доля, суффиксы кругов... -> 0 если GGUF собран
  local name="$1" share="$2"; shift 2
  local w="${S}/${name,,}" g t1
  mkdir -p "${w}"
  g="${w}/gguf/model-q4_0.gguf"
  STEP="synth-${name}"; build_all "$@" || return 1
  STEP="teacher-stop-${name}"; stop_teacher || log "учитель мог остаться — обучению может не хватить памяти"
  if [ -f "${w}/merged/model.safetensors" ] && [ -f "${w}/train_final.csv" ]; then
    log "${name} уже обучена — пропуск merge/train"
  else
    STEP="merge-${name}"; recipe "${w}" "${SYNTH_ALL}" "${share}" merge "${w}/merge.log" || return 1
    log "$(grep -E 'sha256      :|итог|note|synth' "${w}/merge.log" | head -3 | tr '\n' ' ' | tr -d '\r')"
    STEP="train-${name}"; t1=$(date +%s)
    recipe "${w}" "${SYNTH_ALL}" "${share}" train "${w}/train.log" || return 1
    [ -f "${w}/merged/model.safetensors" ] || { err "после обучения нет ${w}/merged/model.safetensors"; return 1; }
    log "${name} обучена за $(( ($(date +%s) - t1) / 60 )) мин; $(grep -E 'eval loss' "${w}/train.log" | tail -1 | tr -d '\r')"
  fi
  STEP="gguf-${name}"
  if [ -f "${g}" ] && [ -f "${w}/gguf/model-q8_0.gguf" ] && [ "${g}" -nt "${w}/merged/model.safetensors" ]; then
    log "GGUF ${name} уже собраны — пропуск"
  else
    recipe "${w}" "${SYNTH_ALL}" "${share}" gguf "${w}/gguf.log" || return 1
  fi
  [ -f "${g}" ] || { err "нет ${g}"; return 1; }
  log "${name}: $(ls -l "${g}" | awk '{print $5}') байт Q4_0, формат $(tr -d '\r' < "${w}/gguf/model.format" 2>/dev/null || echo '?')"
}

gen_f() {   # имя версии
  local name="$1" g="${S}/${1,,}/gguf/model-q4_0.gguf"
  STEP="gen-${name}"
  TUTOR_OUTPUT=compact gen "${name}" "${g}" "${SET_MAIN}" "${NIGHT}/ans_main"
}

one_version() {   # имя, доля, суффиксы кругов... ; ошибки логируются, GPU при этом не простаивает
  local name="$1" share="$2"; shift 2
  if train_f "${name}" "${share}" "$@"; then
    gen_f "${name}" || err "ответы ${name} не получены"
  else
    err "${name}: сборка не удалась — иду дальше"
  fi
  STEP="teacher-start-${name}"
  ensure_teacher || err "учитель не поднялся"
}

# ---------------------------------------------------------------- dry-run
check() {
  if [ -e "$2" ]; then printf '  [есть]     %-30s %s\n' "$1" "$2"
  elif [ "${3:-}" = later ]; then printf '  [позже]    %-30s %s\n' "$1" "$2"
  else printf '  [НЕТ]      %-30s %s\n' "$1" "$2"; MISSING=$((MISSING + 1)); fi
}

if [ "${DRY}" = 1 ]; then
  MISSING=0
  echo "== night_queue: план (dry-run, ничего не запускается)"
  echo "репозиторий: ${ROOT}"
  echo "журнал:      ${LOG}"
  echo "ожидание:    $([ "${START_NOW}" = 1 ] && echo 'нет (--start-now)' || echo "конец night_loop.sh, до ${WAIT_MAX} с")"
  echo "остановка:   ближайшие ${STOP_AT:0:2}:${STOP_AT:2:2} по часам машины (сейчас $(date +%H:%M))"
  echo
  echo "Входы:"
  check "python сервиса (${PY})" "$(command -v "${PY}" || echo "${PY}")"
  check "python обучения" "${TVPY}"
  check "llama-server CUDA" "${LLAMA_SERVER}"
  check "llama-imatrix" "${LLAMA_BIN}/llama-imatrix.exe"
  check "llama-quantize" "${LLAMA_BIN}/llama-quantize.exe"
  check "конвертер HF->GGUF" "${LLAMA_CPP}/convert_hf_to_gguf.py"
  check "учитель GGUF" "${TEACHER_GGUF:-${S}/teacher/*.gguf}"
  check "weak_topics.py" "${ROOT}/scripts/weak_topics.py"
  check "gen_tasks.py" "${ROOT}/data/synth/gen_tasks.py"
  check "gen_refs.py" "${ROOT}/data/synth/gen_refs.py"
  check "audit_synth.py" "${ROOT}/data/synth/audit_synth.py"
  check "final_recipe.py" "${ROOT}/scripts/final_recipe.py"
  check "rubric_compare.py" "${ROOT}/scripts/rubric_compare.py"
  check "слабые темы kk" "${WEAK_KK}"
  check "выборка set_main.csv (night_loop)" "${SET_MAIN}" later
  check "синтетика круга 1 (чистая)" "${SYNTH_R1}" later
  check "F1 (Q4_0)" "${F1_GGUF}" later
  check "F2 (Q4_0)" "${F2_GGUF}" later
  check "внешняя синтетика" "${EXTRA}" later
  echo
  echo "Шаги:"
  echo " 0 wait          ждать исчезновения bash/sh с «night_loop.sh» в командной строке (win_pids), до ${WAIT_MAX} с"
  echo " 1 круг 2        ${PY} scripts/weak_topics.py --out ${NIGHT}/weak_topics_auto.txt; объединить с ${WEAK_KK} -> ${WEAK_R2}"
  echo "                 ${PY} data/synth/gen_tasks.py --topics @${WEAK_R2} --out data/synth/tasks_r2.csv --seed 20261210 --id-start 60001"
  echo "                 ${PY} data/synth/gen_refs.py --tasks data/synth/tasks_r2.csv --prompt v2 --audit-filter --kk-max-len p75 --verify --workers 2"
  echo "                     --out synth_train_r2.csv --rejected synth_rejected_r2.csv --final synth_final_r2.csv --report synth_report_r2.json"
  echo " 2 синтетика     audit_synth --write-clean ${NIGHT}/synth_clean_r2.csv; объединение круг 1 + круг 2 + ${EXTRA} (колонки должны совпасть)"
  echo "                 без дублей по (task, student_answer, language) -> ${SYNTH_ALL}"
  echo " 3 F3            остановить учителя; ${TVPY} scripts/final_recipe.py merge|train|gguf --format compact --work ${S}/f3"
  echo "                 --synth-csv ${SYNTH_ALL} --synth-share 0.3 --require-synth  (логи ${S}/f3/*.log); при ошибке — журнал и п.5"
  echo " 4 ответы, оценка  TUTOR_OUTPUT=compact rubric_compare.py gen --name F3 на ${SET_MAIN}; поднять учителя;"
  echo "                 judge F2 vs F3 и F1 vs F3 (теги f2_f3, f1_f3) -> reports/rubric/"
  echo " 5 до ${STOP_AT:0:2}:${STOP_AT:2:2}       проход r2b (seed 20261211, id-start 70001) + F3b (доля 0.4) + judge F3 vs F3b;"
  echo "                 не начинать проход, если до остановки меньше ${MIN_PASS_MIN} мин; учитель остаётся поднятым"
  echo
  [ "${MISSING}" = 0 ] && echo "Проверка путей: всё на месте." || { echo "Проверка путей: не хватает ${MISSING}."; exit 1; }
  exit 0
fi

# ---------------------------------------------------------------- работа
mkdir -p "${NIGHT}"
DEADLINE="$(deadline_epoch)"
log "==== night_queue: репозиторий ${ROOT}, рабочая папка ${S}, остановка в $(date -d "@${DEADLINE}" '+%F %H:%M')"
for f in "${TVPY}" "${LLAMA_SERVER}" "${TEACHER_GGUF}" "${LLAMA_CPP}/convert_hf_to_gguf.py"; do
  [ -n "${f}" ] && [ -e "${f}" ] || { err "нет ${f:-GGUF учителя}"; exit 1; }
done

STEP="wait-night-loop"
if [ "${START_NOW}" = 1 ]; then
  log "--start-now: night_loop.sh не жду"
else
  t0=$(date +%s)
  while [ -n "$(loop_pids)" ]; do
    [ $(( $(date +%s) - t0 )) -lt "${WAIT_MAX}" ] || { err "night_loop.sh работает дольше ${WAIT_MAX} с — запускаюсь, GPU не простаивает"; break; }
    sleep 60
  done
  log "night_loop.sh завершён; хвост его журнала: $(tail -1 "${LOOP_LOG}" 2>/dev/null | tr -d '\r')"
fi
[ -f "${SET_MAIN}" ] || err "нет ${SET_MAIN} — оценка будет невозможна, но обучение идёт"

STEP="round2"
if build_topics; then
  log "$(tail -1 "${NIGHT}/weak_topics.log" | tr -d '\r')"
  distill_round r2 20261210 60001 || err "круг 2 не удался"
else
  err "список слабых тем не собран — круг 2 пропущен"
fi

R2=(); [ -s "${NIGHT}/synth_clean_r2.csv" ] && R2=(r2)
one_version F3 0.3 "${R2[@]}"

STEP="judge-F3"
if [ -f "${NIGHT}/ans_main/F3/bench_results.json" ] && ensure_teacher; then
  judge "F2=${NIGHT}/ans_main/F2/bench_results.json" "F3=${NIGHT}/ans_main/F3/bench_results.json" f2_f3 \
    "F3 = train.csv + синтетика кругов 1 и 2 (доля 0,3), формат compact (строки, JSON собирает сервис); F2 — формат json. Различие версий — и в данных, и в формате." \
    "Синтетика F3: $(basename "${SYNTH_ALL}"), строк $(( $(wc -l < "${SYNTH_ALL}" 2>/dev/null || echo 1) - 1 ))." || true
  judge "F1=${NIGHT}/ans_main/F1/bench_results.json" "F3=${NIGHT}/ans_main/F3/bench_results.json" f1_f3 \
    "F1 — релизная версия (json); F3 — compact с синтетикой кругов 1 и 2 (доля 0,3)." || true
else
  err "ответов F3 нет или учитель не отвечает — оценка F3 пропущена"
fi

# дополнительные проходы: до остановки, пока хватает времени (GPU не простаивает)
pass=0
SEEDS=(20261211 20261212 20261213 20261214)
LETTERS=(b c d e)
while [ "$(minutes_left)" -ge "${MIN_PASS_MIN}" ] && [ "${pass}" -lt 4 ]; do
  suf="r2${LETTERS[pass]}"; nm="F3${LETTERS[pass]}"
  ids=$(( 70001 + pass * 10000 ))
  STEP="pass-${suf}"
  log "дополнительный проход: ${suf}, seed ${SEEDS[pass]}, id-start ${ids}, до остановки $(minutes_left) мин (сейчас $(now_hm))"
  distill_round "${suf}" "${SEEDS[pass]}" "${ids}" || err "круг ${suf} не удался"
  ALL=("${R2[@]}"); [ -s "${NIGHT}/synth_clean_${suf}.csv" ] && ALL+=("${suf}")
  one_version "${nm}" 0.4 "${ALL[@]}"
  STEP="judge-${nm}"
  if [ -f "${NIGHT}/ans_main/${nm}/bench_results.json" ] && ensure_teacher; then
    judge "F3=${NIGHT}/ans_main/F3/bench_results.json" "${nm}=${NIGHT}/ans_main/${nm}/bench_results.json" "f3_${nm,,}" \
      "${nm}: те же данные плюс проход ${suf}, доля синтетики 0,4; формат compact." || true
  fi
  R2=("${ALL[@]}")
  pass=$((pass + 1))
done

STEP="done"
ensure_teacher || err "учитель не поднят"
log "==== конвейер завершён ($(now_hm)): итоги в ${ROOT}/reports/rubric/, ответы в ${NIGHT}, учитель поднят"

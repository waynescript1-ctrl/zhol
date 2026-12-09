#!/usr/bin/env bash
# Один ночной круг без участия человека (Windows, Git Bash):
#   ждать конца дистилляции (data/synth/gen_refs.py) -> выборки для оценки -> остановить учителя (порт 8090)
#   -> ответы base / ho1 / F1 на выборки (GPU) -> merge + обучение F2 + GGUF по scripts/final_recipe.py
#   -> ответы F2 -> снова запустить учителя той же командой -> оценка по рубрике ТЗ (scripts/rubric_compare.py):
#      1) base vs ho1 на 40 записях отложенных тем (повтор замера 13,1 vs 20,1 из docs/CHECKS.md),
#      2) base vs F1 и 3) F1 vs F2 на выборке unseen_courses (90) + holdout_topics (60).
# Каждый шаг пишет строку в $S/night_loop.log; при ошибке — строка ERROR и стоп (дальше не идём).
# Готовые результаты шагов (ответы, merged, GGUF, кэш оценщика) при повторном запуске не пересчитываются.
#
#   scripts/night_loop.sh --dry-run     # план, команды и проверка путей; ничего не запускает
#   scripts/night_loop.sh               # полный круг
#
# Параметры:
#   --s DIR            рабочая папка (по умолчанию $NIGHT_S или scratchpad сессии)
#   --synth PATH       синтетика для F2 (по умолчанию <репо>/data/synth/synth_final.csv)
#   --distill-pid N    PID gen_refs.py (по умолчанию ищется по командной строке)
#   --wait-max SEC     сколько ждать дистилляцию, по умолчанию 21600 (6 ч)
#   --seed N           seed выборок и порядка A/B, по умолчанию 0
#   --skip-replication без повтора base vs ho1
#   --dry-run
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

S="${NIGHT_S:-C:/Users/wayne/AppData/Local/Temp/claude/667c24a2b1db77ec/d780e831-0c92-4246-b69b-92d81b6373ca/scratchpad}"
SYNTH="" DISTILL_PID="" WAIT_MAX=21600 SEED=0 DRY=0 REPL=1
while [ $# -gt 0 ]; do
  case "$1" in
    --s) S="$2"; shift 2 ;;
    --synth) SYNTH="$2"; shift 2 ;;
    --distill-pid) DISTILL_PID="$2"; shift 2 ;;
    --wait-max) WAIT_MAX="$2"; shift 2 ;;
    --seed) SEED="$2"; shift 2 ;;
    --skip-replication) REPL=0; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,24p' "$0"; exit 0 ;;
    *) echo "неизвестный параметр: $1" >&2; exit 2 ;;
  esac
done

# ---------------------------------------------------------------- пути
SYNTH="${SYNTH:-${ROOT}/data/synth/synth_final.csv}"
SYNTH_OUT="$(dirname "${SYNTH}")/synth_train.csv"      # сырой выход gen_refs (финал пишется после него)
DISTILL_LOG="${S}/distill/full.log"
LOG="${S}/night_loop.log"
NIGHT="${S}/night"                                     # выборки, ответы версий, кэш оценщика
F2W="${S}/f2"                                          # рабочая папка рецепта F2 (merged, gguf, логи)
TVPY="${TVPY:-${S}/tvenv/Scripts/python.exe}"          # python с torch/transformers/peft
PY="${PY:-python}"                                     # python сервиса и бенча
LLAMA_BIN="${S}/llamacuda/bin"
LLAMA_SERVER="${LLAMA_BIN}/llama-server.exe"
LLAMA_CPP="${S}/llama.cpp"
TEACHER_GGUF="$(ls "${S}"/teacher/*.gguf 2>/dev/null | head -1 || true)"
TEACHER_PORT=8090
TEACHER_ARGS=(--jinja -np 2 -c 16384 -ngl 99 --n-cpu-moe 22 -t 8 --host 127.0.0.1 --port "${TEACHER_PORT}")
JUDGE_URL="http://127.0.0.1:${TEACHER_PORT}/v1/chat/completions"
BASE_GGUF="${S}/base-q8.gguf"
HO1_GGUF="${S}/ho1-q8.gguf"
F1_GGUF="${S}/f1build/model-q4_0.gguf"
F2_GGUF="${F2W}/gguf/model-q4_0.gguf"
F2_Q8="${F2W}/gguf/model-q8_0.gguf"
SET_MAIN="${NIGHT}/set_main.csv"                       # 90 unseen + 60 holdout
SET_HO40="${NIGHT}/set_holdout40.csv"                  # 40 holdout (повтор замера)
CACHE="${NIGHT}/judge_cache.jsonl"
GEN_PORT=8082
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1

STEP="start"
TEACHER_STOPPED=0

log() {   # строка в журнал и на экран
  local line
  line="$(date '+%Y-%m-%d %H:%M:%S') [${STEP}] $*"
  echo "${line}"
  [ "${DRY}" = 1 ] || { mkdir -p "$(dirname "${LOG}")"; echo "${line}" >> "${LOG}"; }
}

die() {
  trap - ERR
  local msg="$*"
  echo "$(date '+%Y-%m-%d %H:%M:%S') [${STEP}] ERROR: ${msg}" | tee -a "${LOG}" >&2
  if [ "${TEACHER_STOPPED}" = 1 ] && [ "${STEP}" != "teacher-start" ]; then
    # GPU не простаивает до утра: учитель возвращается, остальное ждёт разбора ошибки
    TEACHER_STOPPED=0
    start_teacher || echo "$(date '+%Y-%m-%d %H:%M:%S') [${STEP}] ERROR: учитель не перезапущен" >> "${LOG}"
  fi
  exit 1
}
trap 'die "команда завершилась с ошибкой (строка ${LINENO})"' ERR

# ---------------------------------------------------------------- процессы Windows
win_pids() {   # имя exe, подстрока командной строки -> PID построчно
  powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='$1'\" | Where-Object { \$_.CommandLine -like '*$2*' } | ForEach-Object { \$_.ProcessId }" 2>/dev/null | tr -d '\r' | grep -E '^[0-9]+$' || true
}
pid_alive() { tasklist //FI "PID eq $1" //NH 2>/dev/null | tr -d '\r' | grep -qw "$1"; }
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
  TEACHER_STOPPED=1
  for _ in $(seq 1 60); do port_busy "${TEACHER_PORT}" || break; sleep 1; done
  port_busy "${TEACHER_PORT}" && die "порт ${TEACHER_PORT} всё ещё занят после остановки"
  sleep 10   # драйверу — освободить VRAM
  log "учитель остановлен; VRAM: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null | tr -d '\r' || echo '?')"
}

start_teacher() {   # та же команда, что днём; процесс отвязан от этого скрипта
  local args out err pid
  out="${S}/teacher_server_night.out"; err="${S}/teacher_server_night.log"
  args="$(printf "'%s'," "-m" "${TEACHER_GGUF}" "${TEACHER_ARGS[@]}")"; args="${args%,}"
  # powershell в подстановке ждёт закрытия канала дочерним процессом — PID пишем в файл и не ждём
  powershell.exe -NoProfile -Command "(Start-Process -FilePath '${LLAMA_SERVER}' -ArgumentList ${args} -WindowStyle Hidden -RedirectStandardOutput '${out}' -RedirectStandardError '${err}' -PassThru).Id" > "${S}/teacher_pid.txt" 2>/dev/null &
  for _ in $(seq 1 20); do [ -s "${S}/teacher_pid.txt" ] && break; sleep 1; done
  pid="$(tr -d '\r\n ' < "${S}/teacher_pid.txt" 2>/dev/null)"
  log "учитель запущен (Start-Process ${pid}): ${LLAMA_SERVER} -m ${TEACHER_GGUF} ${TEACHER_ARGS[*]} (лог ${err})"
  # PID из Start-Process не всегда совпадает с живым процессом — жив ли учитель, смотрим по командной строке
  for i in $(seq 1 600); do
    health_ok "http://127.0.0.1:${TEACHER_PORT}/health" && { log "учитель отвечает на /health"; return 0; }
    if [ $((i % 15)) = 0 ] && [ -z "$(win_pids llama-server.exe "--port ${TEACHER_PORT}")" ]; then
      log "учитель завершился при загрузке (лог ${err})"; return 1
    fi
    sleep 1
  done
  log "учитель не ответил за 600 с"; return 1
}

# ---------------------------------------------------------------- шаги
run_logged() {   # файл лога, команда... — вывод в файл, при ошибке хвост лога в журнал
  local f="$1"; shift
  log "\$ $* > ${f}"
  if ! "$@" > "${f}" 2>&1; then
    tail -5 "${f}" | sed 's/^/    /' >> "${LOG}"
    die "команда не прошла, лог ${f}"
  fi
}

gen() {   # имя, gguf, выборка, папка ответов
  local name="$1" gguf="$2" set="$3" dir="$4"
  [ -f "${gguf}" ] || die "нет ${gguf}"
  mkdir -p "${dir}"
  run_logged "${dir}/${name}.gen.log" "${PY}" scripts/rubric_compare.py gen --gguf "${gguf}" --name "${name}" \
    --csv "${set}" --dir "${dir}" --llama-server "${LLAMA_SERVER}" --port "${GEN_PORT}"
  "${PY}" - "${dir}/${name}/bench_results.json" <<'PY' | while read -r l; do log "${name}: ${l}"; done
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))["metrics"]
print(f"JSON {m['json_ok']:.0%}, утечки {m['leak']:.0%}, язык {m['lang_ok']:.0%}, запасные {m['fallback']:.0%}, "
      f"время {m['latency_avg_s']:.2f} с")
PY
}

judge() {   # выборка, A=путь, B=путь, тег, замечания...
  local set="$1" a="$2" b="$3" tag="$4"; shift 4
  local notes=() n rc
  for n in "$@"; do notes+=(--note "${n}"); done
  log "оценщик: ${a%%=*} против ${b%%=*} на $(basename "${set}")"
  set +e
  "${PY}" scripts/rubric_compare.py judge --csv "${set}" --a "${a}" --b "${b}" --url "${JUDGE_URL}" \
    --seed "${SEED}" --cache "${CACHE}" --tag "${tag}" "${notes[@]}" > "${NIGHT}/judge_${tag}.log" 2>&1
  rc=$?
  set -e
  grep -E '^\*\*Вывод|^Итог:|^ {6}' "${NIGHT}/judge_${tag}.log" | while read -r l; do log "${l}"; done || true
  [ "${rc}" = 0 ] || die "rubric_compare judge код ${rc} (лог ${NIGHT}/judge_${tag}.log)"
}

recipe() {   # шаг final_recipe.py, лог
  run_logged "$2" "${TVPY}" scripts/final_recipe.py "$1" --work "${F2W}" --synth-csv "${SYNTH}" --require-synth \
    --llama-cpp "${LLAMA_CPP}" --bin "${LLAMA_BIN}" --threads 8
}

# ---------------------------------------------------------------- dry-run
check() {   # описание, путь, [later] — later: файл появится по ходу круга
  if [ -e "$2" ]; then printf '  [есть]     %-28s %s\n' "$1" "$2"
  elif [ "${3:-}" = later ]; then printf '  [позже]    %-28s %s\n' "$1" "$2"
  else printf '  [НЕТ]      %-28s %s\n' "$1" "$2"; MISSING=$((MISSING + 1)); fi
}

if [ "${DRY}" = 1 ]; then
  MISSING=0
  echo "== night_loop: план (dry-run, ничего не запускается)"
  echo "репозиторий: ${ROOT}"
  echo "журнал:      ${LOG}"
  echo
  echo "Входы:"
  check "python сервиса (${PY})" "$(command -v "${PY}" || echo "${PY}")"
  check "python обучения" "${TVPY}"
  check "llama-server CUDA" "${LLAMA_SERVER}"
  check "llama-imatrix" "${LLAMA_BIN}/llama-imatrix.exe"
  check "llama-quantize" "${LLAMA_BIN}/llama-quantize.exe"
  check "конвертер HF->GGUF" "${LLAMA_CPP}/convert_hf_to_gguf.py"
  check "учитель GGUF" "${TEACHER_GGUF:-${S}/teacher/*.gguf}"
  check "база (base Q8)" "${BASE_GGUF}"
  check "ho1 (Q8)" "${HO1_GGUF}"
  check "F1 (Q4_0)" "${F1_GGUF}"
  check "train.csv" "${ROOT}/data/train.csv"
  check "unseen_courses.csv" "${ROOT}/data/eval/unseen_courses.csv"
  check "holdout_topics.csv" "${ROOT}/data/synth/holdout_topics.csv"
  check "check.csv (eval при обучении)" "${ROOT}/data/check.csv"
  check "merge_train.py" "${ROOT}/data/synth/merge_train.py"
  check "train_lora.py" "${ROOT}/train/train_lora.py"
  check "build_gguf.py" "${ROOT}/scripts/build_gguf.py"
  check "final_recipe.py" "${ROOT}/scripts/final_recipe.py"
  check "rubric_compare.py" "${ROOT}/scripts/rubric_compare.py"
  check "judge_local.py" "${ROOT}/bench/judge_local.py"
  check "лог дистилляции" "${DISTILL_LOG}"
  check "синтетика (после gen_refs)" "${SYNTH}" later
  check "F2 Q4_0 (после шага 6)" "${F2_GGUF}" later
  echo
  echo "Процессы сейчас:"
  dp="${DISTILL_PID:-$(win_pids python.exe gen_refs.py | head -1)}"
  echo "  gen_refs.py: ${dp:-не найден}  (последняя строка лога: $(tail -1 "${DISTILL_LOG}" 2>/dev/null | tr -d '\r'))"
  tp="$(win_pids llama-server.exe "--port ${TEACHER_PORT}" | tr '\n' ' ')"
  echo "  учитель на ${TEACHER_PORT}: ${tp:-не найден}"
  port_busy "${GEN_PORT}" && echo "  ВНИМАНИЕ: порт ${GEN_PORT} (ответы версий) занят" || echo "  порт ${GEN_PORT} свободен"
  echo "  VRAM: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null | tr -d '\r' || echo '?')"
  echo
  echo "Шаги:"
  echo " 1 wait-distill  ждать выхода gen_refs.py (PID ${dp:-?}) или строки «rc=»/«итоговый набор» в ${DISTILL_LOG};"
  echo "                 затем ${SYNTH} должен быть не старше $(basename "${SYNTH_OUT}") и не пуст; предел ${WAIT_MAX} с"
  echo " 2 sets          ${PY} scripts/rubric_compare.py make-set --out ${SET_MAIN} --holdout-n 60 --seed ${SEED}"
  echo "                 ${PY} scripts/rubric_compare.py make-set --no-unseen --holdout-n 40 --out ${SET_HO40} --seed ${SEED}"
  echo " 3 teacher-stop  taskkill по PID llama-server с «--port ${TEACHER_PORT}», ждать освобождения порта"
  echo " 4 gen-before    rubric_compare.py gen (llama-server -ngl 99 на ${GEN_PORT}, FEWSHOT_K=0):"
  [ "${REPL}" = 1 ] && echo "                   base, ho1 на ${SET_HO40}"
  echo "                   base, F1 на ${SET_MAIN}"
  echo " 5 merge         ${TVPY} scripts/final_recipe.py merge --work ${F2W} --synth-csv ${SYNTH} --require-synth"
  echo " 6 train         ${TVPY} scripts/final_recipe.py train --work ${F2W}  > ${F2W}/train.log"
  echo "                 (рецепт: bs 4×4, q,k,v,o,gate,up,down, 2 эпохи, lr 2e-4, r 32 -> ${F2W}/merged)"
  echo " 7 gguf          ${TVPY} scripts/final_recipe.py gguf --work ${F2W} --llama-cpp ${LLAMA_CPP} --bin ${LLAMA_BIN}"
  echo "                 (imatrix, Q4_0 и Q8_0 -> ${F2W}/gguf)"
  echo " 8 gen-F2        F2 на ${SET_MAIN}"
  echo " 9 teacher-start ${LLAMA_SERVER} -m ${TEACHER_GGUF} ${TEACHER_ARGS[*]}"
  echo "10 judge         rubric_compare.py judge (оценщик ${JUDGE_URL}, кэш ${CACHE}) -> reports/rubric/<дата>_<A>_vs_<B>_<тег>.{json,md}:"
  [ "${REPL}" = 1 ] && echo "                   base vs ho1, holdout40 (повтор 13,1 vs 20,1)"
  echo "                   base vs F1, main"
  echo "                   F1 vs F2, main"
  echo
  [ "${MISSING}" = 0 ] && echo "Проверка путей: всё на месте." || { echo "Проверка путей: не хватает ${MISSING}."; exit 1; }
  exit 0
fi

# ---------------------------------------------------------------- круг
mkdir -p "${NIGHT}" "${F2W}"
log "==== ночной круг: репозиторий ${ROOT}, рабочая папка ${S}"
for f in "${TVPY}" "${LLAMA_SERVER}" "${TEACHER_GGUF}" "${BASE_GGUF}" "${F1_GGUF}" "${LLAMA_CPP}/convert_hf_to_gguf.py"; do
  [ -n "${f}" ] && [ -e "${f}" ] || die "нет ${f:-GGUF учителя}"
done
[ "${REPL}" = 0 ] || [ -f "${HO1_GGUF}" ] || die "нет ${HO1_GGUF} (или --skip-replication)"

STEP="wait-distill"
DISTILL_PID="${DISTILL_PID:-$(win_pids python.exe gen_refs.py | head -1)}"
t0=$(date +%s)
if [ -n "${DISTILL_PID}" ]; then
  log "жду gen_refs.py PID ${DISTILL_PID}: $(tail -1 "${DISTILL_LOG}" 2>/dev/null | tr -d '\r')"
  while pid_alive "${DISTILL_PID}"; do
    [ $(( $(date +%s) - t0 )) -lt "${WAIT_MAX}" ] || die "gen_refs.py работает дольше ${WAIT_MAX} с"
    sleep 60
  done
else
  log "процесс gen_refs.py не найден — смотрю журнал"
fi
grep -q "итоговый набор\|rc=" "${DISTILL_LOG}" || die "gen_refs.py завершился без итогового набора: $(tail -1 "${DISTILL_LOG}" | tr -d '\r')"
rc_line="$(grep -o 'rc=[0-9]*' "${DISTILL_LOG}" | tail -1 || true)"
case "${rc_line}" in ""|rc=0|rc=2) ;; *) die "gen_refs.py: ${rc_line}" ;; esac
grep -q "без ответа сервера" "${DISTILL_LOG}" && log "ВНИМАНИЕ: $(grep 'без ответа сервера' "${DISTILL_LOG}" | tail -1 | tr -d '\r') — берём что есть"
[ -s "${SYNTH}" ] || die "нет ${SYNTH}"
[ "${SYNTH_OUT}" -nt "${SYNTH}" ] && die "${SYNTH} старше ${SYNTH_OUT}: итоговый набор не пересобран"
log "дистилляция готова: ${SYNTH}, строк $(( $(wc -l < "${SYNTH}") - 1 )); $(grep 'итог' "${DISTILL_LOG}" | tail -1 | tr -d '\r')"
# чистка синтетики детекторами data/synth/audit_synth.py (уходят диагнозы-«или», шаги с готовыми вычислениями, «вы», русизмы в kk)
if "${PY}" data/synth/audit_synth.py --synth "${SYNTH}" --write-clean "${NIGHT}/synth_clean.csv" > "${NIGHT}/audit.log" 2>&1; then
  SYNTH="${NIGHT}/synth_clean.csv"; log "синтетика очищена: ${SYNTH}, строк $(( $(wc -l < "${SYNTH}") - 1 ))"
else log "чистка синтетики не удалась (см. ${NIGHT}/audit.log), беру неочищенный набор"; fi

if [ "${FROM_JUDGE:-0}" != 1 ]; then
STEP="sets"
run_logged "${NIGHT}/sets.log" "${PY}" scripts/rubric_compare.py make-set --out "${SET_MAIN}" --holdout-n 60 --seed "${SEED}"
log "$(tail -1 "${NIGHT}/sets.log" | tr -d '\r')"
if [ "${REPL}" = 1 ]; then
  run_logged "${NIGHT}/sets40.log" "${PY}" scripts/rubric_compare.py make-set --no-unseen --holdout-n 40 --out "${SET_HO40}" --seed "${SEED}"
  log "$(tail -1 "${NIGHT}/sets40.log" | tr -d '\r')"
fi

STEP="teacher-stop"
stop_teacher

STEP="gen-before"
if [ "${REPL}" = 1 ]; then
  gen base "${BASE_GGUF}" "${SET_HO40}" "${NIGHT}/ans_ho40"
  gen ho1 "${HO1_GGUF}" "${SET_HO40}" "${NIGHT}/ans_ho40"
fi
gen base "${BASE_GGUF}" "${SET_MAIN}" "${NIGHT}/ans_main"
gen F1 "${F1_GGUF}" "${SET_MAIN}" "${NIGHT}/ans_main"

if [ -f "${F2W}/merged/model.safetensors" ] && [ -f "${F2W}/train_final.csv" ]; then
  STEP="train"; log "F2 уже обучена (${F2W}/merged) — пропуск merge и train"
else
  STEP="merge"; recipe merge "${F2W}/merge.log"
  log "$(grep -E 'sha256      :|итог|note|synth' "${F2W}/merge.log" | head -3 | tr '\n' ' ' | tr -d '\r')"
  STEP="train"; t1=$(date +%s)
  recipe train "${F2W}/train.log"
  [ -f "${F2W}/merged/model.safetensors" ] || die "после обучения нет ${F2W}/merged/model.safetensors"
  log "F2 обучена за $(( ($(date +%s) - t1) / 60 )) мин; $(grep -E 'eval loss' "${F2W}/train.log" | tail -1 | tr -d '\r')"
fi

STEP="gguf"
if [ -f "${F2_GGUF}" ] && [ -f "${F2_Q8}" ] && [ "${F2_GGUF}" -nt "${F2W}/merged/model.safetensors" ]; then
  log "GGUF F2 уже собраны — пропуск"
else
  recipe gguf "${F2W}/gguf.log"
fi
[ -f "${F2_GGUF}" ] && [ -f "${F2_Q8}" ] || die "нет ${F2_GGUF} или ${F2_Q8}"
log "F2: $(ls -l "${F2_GGUF}" | awk '{print $5}') байт Q4_0, $(ls -l "${F2_Q8}" | awk '{print $5}') байт Q8_0"

STEP="gen-F2"
gen F2 "${F2_GGUF}" "${SET_MAIN}" "${NIGHT}/ans_main"

STEP="teacher-start"
if [ -n "$(win_pids llama-server.exe "--port ${TEACHER_PORT}")" ]; then
  log "учитель уже запущен"
else
  start_teacher || die "учитель не поднялся"
fi
TEACHER_STOPPED=0

fi  # FROM_JUDGE
STEP="judge"
if [ "${REPL}" = 1 ]; then
  judge "${SET_HO40}" "base=${NIGHT}/ans_ho40/base/bench_results.json" "ho1=${NIGHT}/ans_ho40/ho1/bench_results.json" \
    holdout40 \
    "Повтор замера docs/CHECKS.md (base 13,1 против ho1 20,1 на 40 записях отложенных тем). Исходная выборка из 40 не сохранена — здесь 40 других записей тех же тем (поровну ru/kk, seed ${SEED}), оценщик — учитель на 8090." \
    "ho1 обучена без отложенных тем (train_minus_holdout), base и ho1 — Q8_0."
fi
judge "${SET_MAIN}" "base=${NIGHT}/ans_main/base/bench_results.json" "F1=${NIGHT}/ans_main/F1/bench_results.json" main \
  "Источник unseen — задачи учебных пакетов, которых не видела ни одна версия. Источник holdout — отложенные темы: F1 обучена на всём train.csv и эти темы видела, честная часть — unseen." \
  "base — Q8_0, F1 — Q4_0 с imatrix (как в релизе)."
judge "${SET_MAIN}" "F1=${NIGHT}/ans_main/F1/bench_results.json" "F2=${NIGHT}/ans_main/F2/bench_results.json" main \
  "Обе версии — Q4_0 с imatrix, один рецепт; F2 = train.csv + синтетика учителя (доля 0,3). Отложенные темы (holdout) видели обе версии; новые для обеих — unseen." \
  "Синтетика F2: $(basename "${SYNTH}"), доля 0,3 (scripts/final_recipe.py)."

STEP="done"
log "==== круг завершён: итоги в ${ROOT}/reports/rubric/, ответы в ${NIGHT}, F2 в ${F2W}/gguf"

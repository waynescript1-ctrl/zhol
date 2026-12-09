#!/usr/bin/env bash
# Все замеры финальной модели одним запуском: каждый шаг вызывает уже существующий инструмент,
# пишет строку в reports/bench_all/<дата>/log.txt и кладёт туда компактные артефакты.
# Ошибка шага не останавливает остальные; в конце таблица OK/FAIL/SKIP и compare.md.
#
#   scripts/bench_all.sh MODEL=models/model.gguf              # полный прогон
#   scripts/bench_all.sh MODEL=... --quick                    # короткие выборки (проверка цепочки)
#   scripts/bench_all.sh MODEL=... --skip-image --skip-judge
#   scripts/bench_all.sh MODEL=... --dry-run                  # план, команды, наличие инструментов
#   make bench-all MODEL=... [ARGS="--quick"]
#
# Шаги (в таком порядке):
#   image     scripts/check_image.sh: образ 4 CPU / 8 ГБ, полный бенч data/check.csv, скорость;
#             chrF к эталонам (bench/score_ref.py). Образ собирается из models/model.gguf,
#             поэтому MODEL должен быть этим файлом (иначе FAIL с причиной).
#   heldout   ответы MODEL на data/synth/holdout_topics.csv и data/eval/unseen_courses.csv
#             (scripts/rubric_compare.py gen: llama-server, бэкенд llamacpp, FEWSHOT_K=0)
#             и chrF ru/kk (bench/score_ref.py). Скорость здесь не главная (llama-server на GPU).
#   speed     bench/speed_sweep.py одной точкой (настройки образа или SWEEP_ARGS) и --slow-cpu.
#   rubric    scripts/rubric_compare.py make-set/gen/judge: MODEL против PREV (предыдущая лучшая
#             версия: GGUF или bench_results.json на той же выборке), если оценщик отвечает.
#   parity    scripts/kk_parity.py по всем прогонам выше + bench/lang_audit.py по каждому.
#   numbers   scripts/project_numbers.py collect + apply (в --quick только --check: неполные
#             прогоны в docs не пишутся).
#   release   scripts/release_check.py (--offline, если не заданы REPO/TAG/KAGGLE).
#   compare   scripts/bench_compare.py: мы против цифр из data/competitors_public.json.
#
# Переменные окружения: MODEL, PREV, PREV_NAME (prev), LLAMA_SERVER (llama-server), PY,
#   JUDGE_URL (http://127.0.0.1:8090/v1/chat/completions), GEN_PORT (8082), SWEEP_PORT (8111),
#   SWEEP_ARGS (точка перебора), DATE (сегодня), OUT (reports/bench_all/$DATE), REPO, TAG, KAGGLE.
# Код выхода: 0 — FAIL нет; 1 — есть FAIL; 2 — неверные параметры.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}" || exit 2
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1

QUICK=0 SKIP_IMAGE=0 SKIP_JUDGE=0 DRY=0
MODEL="${MODEL:-}" PREV="${PREV:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    MODEL=*) MODEL="${1#MODEL=}"; shift ;;
    PREV=*) PREV="${1#PREV=}"; shift ;;
    --model) MODEL="${2:-}"; shift 2 ;;
    --prev) PREV="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --quick) QUICK=1; shift ;;
    --skip-image) SKIP_IMAGE=1; shift ;;
    --skip-judge) SKIP_JUDGE=1; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
    *) echo "неизвестный параметр: $1" >&2; exit 2 ;;
  esac
done
[ -n "${MODEL}" ] || { echo "нужен MODEL=путь/к/model.gguf" >&2; exit 2; }

if [ -z "${PY:-}" ]; then
  if command -v python3 >/dev/null 2>&1 && python3 -c "" >/dev/null 2>&1; then PY=python3; else PY=python; fi
fi
DATE="${DATE:-$(date +%F)}"
OUT="${OUT:-reports/bench_all/${DATE}}"
LLAMA_SERVER="${LLAMA_SERVER:-llama-server}"
JUDGE_URL="${JUDGE_URL:-http://127.0.0.1:8090/v1/chat/completions}"
PREV_NAME="${PREV_NAME:-prev}"
GEN_PORT="${GEN_PORT:-8082}"
SWEEP_PORT="${SWEEP_PORT:-8111}"
SWEEP_ARGS="${SWEEP_ARGS:---fewshot 0 --max-tokens 320 --ctx 2048 --batch 0 --fa default --cache-reuse 0 --mlock 0}"
CHECK_CSV=data/check.csv
HOLDOUT_CSV=data/synth/holdout_topics.csv
UNSEEN_CSV=data/eval/unseen_courses.csv
COMPETITORS="${COMPETITORS:-data/competitors_public.json}"

# --quick: короткие выборки только для проверки цепочки, цифры из них никуда не пишутся
if [ "${QUICK}" = 1 ]; then
  IMAGE_LIMIT=10 HELD_N=10 SWEEP_N=5 SLOW_N=5 RUBRIC_HOLDOUT_N=10 RUBRIC_LIMIT=10
else
  IMAGE_LIMIT="" HELD_N="" SWEEP_N=30 SLOW_N=20 RUBRIC_HOLDOUT_N=60 RUBRIC_LIMIT=""
fi

TOOLS=(scripts/check_image.sh bench/run_bench.py bench/score_ref.py bench/speed_sweep.py bench/lang_audit.py
       scripts/rubric_compare.py scripts/kk_parity.py scripts/project_numbers.py scripts/release_check.py
       scripts/bench_compare.py)
STEPS=(image heldout speed rubric parity numbers release compare)

csv_rows() { "${PY}" -c "import csv,sys;print(len(list(csv.DictReader(open(sys.argv[1],encoding='utf-8')))))" "$1" 2>/dev/null || echo "?"; }

# ---------------------------------------------------------------- план (--dry-run)
if [ "${DRY}" = 1 ]; then
  echo "План bench_all (${DATE}$([ "${QUICK}" = 1 ] && echo ", --quick")), папка ${OUT}"
  echo "MODEL=${MODEL}  PREV=${PREV:-нет}  LLAMA_SERVER=${LLAMA_SERVER}  PY=${PY}"
  n_check=$(csv_rows "${CHECK_CSV}"); n_hold=$(csv_rows "${HOLDOUT_CSV}"); n_unseen=$(csv_rows "${UNSEEN_CSV}")
  echo
  echo "1. image   $([ "${SKIP_IMAGE}" = 1 ] && echo "ПРОПУСК (--skip-image)" || echo "LIMIT=${IMAGE_LIMIT:-все ${n_check}} bash scripts/check_image.sh; ${PY} -m bench.score_ref --csv ${CHECK_CSV} ${OUT}/check/bench_results.json --json ${OUT}/check/score.json")"
  echo "2. heldout ${PY} scripts/rubric_compare.py gen --gguf ${MODEL} --name holdout|unseen --csv <CSV> --dir ${OUT}/runs --port ${GEN_PORT}; ${PY} -m bench.score_ref ...  (записей: ${HELD_N:-${n_hold}} + ${HELD_N:-${n_unseen}})"
  echo "3. speed   ${PY} -m bench.speed_sweep --model ${MODEL} --limit ${SWEEP_N} --no-combo ${SWEEP_ARGS} --out-dir ${OUT}/sweep; то же --slow-cpu --limit ${SLOW_N} --out-dir ${OUT}/sweep_slow"
  if [ "${SKIP_JUDGE}" = 1 ]; then echo "4. rubric  ПРОПУСК (--skip-judge)"
  elif [ -z "${PREV}" ]; then echo "4. rubric  ПРОПУСК (не задан PREV)"
  else
    case "${PREV}" in *.json) how="готовые ответы ${PREV}" ;; *) how="gen ${PREV_NAME} из ${PREV}" ;; esac
    echo "4. rubric  make-set (unseen ${n_unseen} + holdout ${RUBRIC_HOLDOUT_N}) -> gen final -> ${how} -> judge ${PREV_NAME} vs final${RUBRIC_LIMIT:+ (--limit ${RUBRIC_LIMIT})} (${JUDGE_URL}; доступность проверяется при запуске)"
  fi
  echo "5. parity  ${PY} scripts/kk_parity.py --run check|holdout|unseen ... --rubric-dir ${OUT}/rubric; ${PY} -m bench.lang_audit --fix-kk <прогон> --csv <CSV>"
  if [ "${QUICK}" = 1 ]; then echo "6. numbers ${PY} scripts/project_numbers.py --check (quick: в docs ничего не пишется)"
  else echo "6. numbers ${PY} scripts/project_numbers.py collect --ours-bench/--ours-speed/--ours-score/--ours-holdout-score (что есть) && apply"; fi
  echo "7. release ${PY} scripts/release_check.py $([ -n "${REPO:-}${TAG:-}${KAGGLE:-}" ] && echo "${REPO:+--repo ${REPO}} ${TAG:+--tag ${TAG}} ${KAGGLE:+--kaggle ${KAGGLE}}" || echo "--offline")"
  echo "8. compare ${PY} scripts/bench_compare.py --run-dir ${OUT} --competitors ${COMPETITORS}"
  echo
  echo "Наличие:"
  missing=0
  mark() { if [ "$2" = 1 ]; then echo "  ✓ $1"; else echo "  ✗ $1"; [ "${3:-}" = req ] && missing=$((missing + 1)); fi; }
  for t in "${TOOLS[@]}"; do [ -f "$t" ] && mark "$t" 1 || mark "$t" 0 req; done
  for c in "${CHECK_CSV}" "${HOLDOUT_CSV}" "${UNSEEN_CSV}"; do [ -f "$c" ] && mark "$c" 1 || mark "$c" 0 req; done
  "${PY}" -c "" >/dev/null 2>&1 && mark "python (${PY})" 1 || mark "python (${PY})" 0 req
  [ -f "${MODEL}" ] && mark "MODEL ${MODEL}" 1 || mark "MODEL ${MODEL}" 0
  { [ -x "${LLAMA_SERVER}" ] || command -v "${LLAMA_SERVER}" >/dev/null 2>&1; } && mark "llama-server (${LLAMA_SERVER})" 1 || mark "llama-server (${LLAMA_SERVER})" 0
  if [ "${SKIP_IMAGE}" != 1 ]; then
    command -v docker >/dev/null 2>&1 && mark "docker" 1 || mark "docker" 0
    [ -f models/model.gguf ] && mark "models/model.gguf (из него собирается образ)" 1 || mark "models/model.gguf (из него собирается образ)" 0
  fi
  if [ -n "${PREV}" ] && [ "${SKIP_JUDGE}" != 1 ]; then [ -f "${PREV}" ] && mark "PREV ${PREV}" 1 || mark "PREV ${PREV}" 0; fi
  [ -f "${COMPETITORS}" ] && mark "${COMPETITORS}" 1 || mark "${COMPETITORS} (без него в compare.md только наши цифры)" 0
  echo
  echo "Порядок времени (оценка, не замер): image — сборка образа без кэша + ${IMAGE_LIMIT:-${n_check}} записей при среднем ≤ 10 с;"
  echo "heldout — ${HELD_N:-$((n_hold + n_unseen))} записей на GPU; speed — ${SWEEP_N} + ${SLOW_N} записей на CPU;"
  echo "rubric — 2 × ответы на выборку + 3 вызова оценщика на запись (самый долгий шаг, если оценщик на CPU)."
  [ "${missing}" = 0 ] && { echo "Инструменты на месте."; exit 0; }
  echo "Не хватает обязательных файлов: ${missing}" >&2; exit 1
fi

# ---------------------------------------------------------------- запуск шагов
mkdir -p "${OUT}/logs" || exit 2
LOG="${OUT}/log.txt"
: > "${LOG}"
# итоги шагов: переменные STATUS_<шаг>, SECS_<шаг>, NOTES_<шаг> (bash 3.2 на macOS без declare -A)
kv_set() { printf -v "$1_$2" '%s' "$3"; }
kv() { local v="$1_$2"; printf '%s' "${!v:-}"; }
NOTE=""
SKIP_RC=75

log() { printf '%s %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "${LOG}"; }

compact_log() {  # длинный лог шага: первые 40 и последние 200 строк
  local f="$1" n
  n=$(wc -l < "$f" 2>/dev/null || echo 0)
  if [ "${n}" -gt 260 ]; then
    { head -n 40 "$f"; echo "... пропущено $((n - 240)) строк ..."; tail -n 200 "$f"; } > "$f.tmp" && mv "$f.tmp" "$f"
  fi
}

run_step() {
  local id="$1" fn="$2" t0=${SECONDS} rc st
  NOTE=""
  log "START ${id}"
  "${fn}" > "${OUT}/logs/${id}.log" 2>&1
  rc=$?
  compact_log "${OUT}/logs/${id}.log"
  case "${rc}" in 0) st=OK ;; "${SKIP_RC}") st=SKIP ;; *) st=FAIL ;; esac
  kv_set STATUS "${id}" "${st}"; kv_set SECS "${id}" "$((SECONDS - t0))"; kv_set NOTES "${id}" "${NOTE}"
  log "${st} ${id} $(kv SECS "${id}")s${NOTE:+ — ${NOTE}} (лог: ${OUT}/logs/${id}.log)"
}

subset_csv() {  # subset_csv SRC DST N: до N записей, поровну ru/kk, в исходном порядке
  "${PY}" - "$1" "$2" "$3" <<'PYEOF'
import csv, sys
src, dst, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
with open(src, encoding="utf-8", newline="") as f:
    r = csv.DictReader(f); rows = list(r); fields = r.fieldnames
take, per = [], {}
for row in rows:
    lang = row.get("language", "")
    if per.get(lang, 0) < (n + 1) // 2 and len(take) < n:
        per[lang] = per.get(lang, 0) + 1; take.append(row)
with open(dst, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(take)
print(f"{dst}: {len(take)} записей")
PYEOF
}

step_image() {
  [ "${SKIP_IMAGE}" = 1 ] && { NOTE="--skip-image"; return ${SKIP_RC}; }
  [ -f "${MODEL}" ] || { NOTE="нет файла ${MODEL}"; return 1; }
  if [ ! -f models/model.gguf ] || ! cmp -s "${MODEL}" models/model.gguf; then
    NOTE="образ собирается из models/model.gguf, а MODEL — другой файл: положите его туда"; return 1
  fi
  local rc=0
  LIMIT="${IMAGE_LIMIT}" bash scripts/check_image.sh || rc=$?
  mkdir -p "${OUT}/check"
  cp BENCH_REPORT.md bench_results.json "${OUT}/check/" 2>/dev/null
  cp reports/speed.json "${OUT}/check/speed.json" 2>/dev/null
  if [ -f "${OUT}/check/bench_results.json" ]; then
    "${PY}" -m bench.score_ref --csv "${CHECK_CSV}" "${OUT}/check/bench_results.json" --json "${OUT}/check/score.json" || rc=1
  else rc=1; fi
  [ "${rc}" = 0 ] || NOTE="check_image или score_ref с ошибкой, см. лог"
  return "${rc}"
}

step_heldout() {
  [ -f "${MODEL}" ] || { NOTE="нет файла ${MODEL}"; return 1; }
  local rc=0 name csv
  mkdir -p "${OUT}/runs" "${OUT}/sets"
  for name in holdout unseen; do
    csv="${HOLDOUT_CSV}"; [ "${name}" = unseen ] && csv="${UNSEEN_CSV}"
    if [ -n "${HELD_N}" ]; then subset_csv "${csv}" "${OUT}/sets/${name}.csv" "${HELD_N}" || { rc=1; continue; }; csv="${OUT}/sets/${name}.csv"; fi
    echo "== ${name}: ${csv}"
    if "${PY}" scripts/rubric_compare.py gen --gguf "${MODEL}" --name "${name}" --csv "${csv}" --dir "${OUT}/runs" \
         --llama-server "${LLAMA_SERVER}" --port "${GEN_PORT}"; then
      rm -rf "${OUT}/runs/${name}/reports"   # копия отчёта, такая же есть рядом
      "${PY}" -m bench.score_ref --csv "${csv}" "${OUT}/runs/${name}/bench_results.json" \
        --json "${OUT}/runs/${name}/score.json" || rc=1
      echo "${csv}" > "${OUT}/runs/${name}/csv.txt"
    else rc=1; NOTE="${NOTE}${name}: gen с ошибкой; "; fi
  done
  return "${rc}"
}

step_speed() {
  [ -f "${MODEL}" ] || { NOTE="нет файла ${MODEL}"; return 1; }
  local rc=0
  # shellcheck disable=SC2086
  "${PY}" -m bench.speed_sweep --llama-bin "${LLAMA_SERVER}" --model "${MODEL}" --limit "${SWEEP_N}" \
    --port "${SWEEP_PORT}" --no-combo ${SWEEP_ARGS} --out-dir "${OUT}/sweep" || rc=1
  # shellcheck disable=SC2086
  "${PY}" -m bench.speed_sweep --slow-cpu --llama-bin "${LLAMA_SERVER}" --model "${MODEL}" --limit "${SLOW_N}" \
    --port "${SWEEP_PORT}" --no-combo ${SWEEP_ARGS} --out-dir "${OUT}/sweep_slow" || rc=1
  if grep -q "НЕ ОК" "${OUT}/sweep_slow/sweep.md" 2>/dev/null; then rc=1; NOTE="slow-cpu: НЕ ОК (см. sweep_slow/sweep.md)"; fi
  for d in sweep sweep_slow; do [ -f "${OUT}/${d}/sweep.md" ] || { rc=1; NOTE="${NOTE} нет ${d}/sweep.md"; }; done
  return "${rc}"
}

judge_up() {
  "${PY}" -c "import sys,urllib.request
try: sys.exit(0 if urllib.request.urlopen(sys.argv[1].split('/v1/')[0]+'/health',timeout=5).status==200 else 1)
except Exception: sys.exit(1)" "${JUDGE_URL}"
}

step_rubric() {
  [ "${SKIP_JUDGE}" = 1 ] && { NOTE="--skip-judge"; return ${SKIP_RC}; }
  [ -n "${PREV}" ] || { NOTE="не задан PREV (предыдущая лучшая версия)"; return ${SKIP_RC}; }
  [ -f "${PREV}" ] || { NOTE="нет файла PREV ${PREV}"; return 1; }
  judge_up || { NOTE="оценщик не отвечает (${JUDGE_URL})"; return ${SKIP_RC}; }
  local R="${OUT}/rubric" set prev_res rc=0
  set="${R}/set.csv"
  mkdir -p "${R}/runs"
  "${PY}" scripts/rubric_compare.py make-set --holdout-n "${RUBRIC_HOLDOUT_N}" --out "${set}" || return 1
  "${PY}" scripts/rubric_compare.py gen --gguf "${MODEL}" --name final --csv "${set}" --dir "${R}/runs" \
    --llama-server "${LLAMA_SERVER}" --port "${GEN_PORT}" || { NOTE="gen final с ошибкой"; return 1; }
  case "${PREV}" in
    *.json) prev_res="${PREV}" ;;
    *) "${PY}" scripts/rubric_compare.py gen --gguf "${PREV}" --name "${PREV_NAME}" --csv "${set}" --dir "${R}/runs" \
         --llama-server "${LLAMA_SERVER}" --port "${GEN_PORT}" || { NOTE="gen ${PREV_NAME} с ошибкой"; return 1; }
       prev_res="${R}/runs/${PREV_NAME}/bench_results.json" ;;
  esac
  rm -rf "${R}/runs/final/reports" "${R}/runs/${PREV_NAME}/reports"
  local extra=()
  [ -n "${RUBRIC_LIMIT}" ] && extra+=(--limit "${RUBRIC_LIMIT}")
  "${PY}" scripts/rubric_compare.py judge --csv "${set}" --a "${PREV_NAME}=${prev_res}" --b "final=${R}/runs/final/bench_results.json" \
    --url "${JUDGE_URL}" --reports "${R}" --cache "${R}/judge_cache.jsonl" --date "${DATE}" \
    ${extra[@]+"${extra[@]}"} || rc=$?
  case "${rc}" in
    0) ;;
    3) NOTE="оценщик перестал отвечать"; return 1 ;;
    4) NOTE="у оценщика много ошибок — итогу не верить"; return 1 ;;
    *) return 1 ;;
  esac
}

runs_available() {  # печатает "метка CSV bench_results.json" для готовых прогонов
  [ -f "${OUT}/check/bench_results.json" ] && echo "check ${CHECK_CSV} ${OUT}/check/bench_results.json"
  local n
  for n in holdout unseen; do
    [ -f "${OUT}/runs/${n}/bench_results.json" ] && echo "${n} $(cat "${OUT}/runs/${n}/csv.txt" 2>/dev/null || echo "?") ${OUT}/runs/${n}/bench_results.json"
  done
}

step_parity() {
  local args=() rc=0 label csv res code
  while read -r label csv res; do
    [ -n "${label}" ] && args+=(--run "${label}" "${csv}" "${res}")
  done < <(runs_available)
  [ ${#args[@]} -gt 0 ] || { NOTE="нет прогонов (image/heldout не дали bench_results.json)"; return ${SKIP_RC}; }
  "${PY}" scripts/kk_parity.py "${args[@]}" --rubric-dir "${OUT}/rubric" --json "${OUT}/kk_parity.json" \
    > "${OUT}/kk_parity.md" || rc=1
  cat "${OUT}/kk_parity.md"
  while read -r label csv res; do
    [ -n "${label}" ] || continue
    code=0
    "${PY}" -m bench.lang_audit --fix-kk "${res}" --csv "${csv}" --json "${OUT}/lang_audit_${label}.json" || code=$?
    case "${code}" in 0) ;; 1) NOTE="${NOTE}${label}: есть смешение языков; " ;; *) rc=1 ;; esac
  done < <(runs_available)
  return "${rc}"
}

step_numbers() {
  if [ "${QUICK}" = 1 ]; then
    NOTE="quick: только --check, в docs не пишется"
    "${PY}" scripts/project_numbers.py --check
    return 0   # расхождения до финальных цифр ожидаемы, вывод — в логе
  fi
  local args=()
  [ -f "${OUT}/check/bench_results.json" ] && args+=(--ours-bench "${OUT}/check/bench_results.json")
  [ -f "${OUT}/check/speed.json" ] && args+=(--ours-speed "${OUT}/check/speed.json")
  [ -f "${OUT}/check/score.json" ] && args+=(--ours-score "${OUT}/check/score.json")
  [ -f "${OUT}/runs/holdout/score.json" ] && args+=(--ours-holdout-score "${OUT}/runs/holdout/score.json")
  [ ${#args[@]} -gt 0 ] || NOTE="модельных файлов нет — обновлены только счётные числа"
  "${PY}" scripts/project_numbers.py collect ${args[@]+"${args[@]}"} || return 1
  "${PY}" scripts/project_numbers.py apply || return 1
  "${PY}" scripts/project_numbers.py --check > "${OUT}/numbers_check.txt" 2>&1
  cat "${OUT}/numbers_check.txt"
  return 0
}

step_release() {
  local args=()
  [ -n "${REPO:-}" ] && args+=(--repo "${REPO}")
  [ -n "${TAG:-}" ] && args+=(--tag "${TAG}")
  [ -n "${KAGGLE:-}" ] && args+=(--kaggle "${KAGGLE}")
  [ ${#args[@]} -gt 0 ] || args+=(--offline)
  local rc=0
  "${PY}" scripts/release_check.py "${args[@]}" > "${OUT}/release_check.txt" 2>&1 || rc=$?
  cat "${OUT}/release_check.txt"
  [ "${rc}" = 0 ] || NOTE="есть непройденные пункты (✗)"
  return "${rc}"
}

write_summary() {
  local id st
  {
    echo "# Полный замер ${DATE}"
    echo
    echo "MODEL: \`${MODEL}\`$([ "${QUICK}" = 1 ] && echo " — **quick: короткие выборки, цифры не итоговые**")"
    echo
    echo "| шаг | итог | время, с | замечание |"
    echo "|---|---|---:|---|"
    for id in "${STEPS[@]}"; do
      [ -n "$(kv STATUS "${id}")" ] || continue
      echo "| ${id} | $(kv STATUS "${id}") | $(kv SECS "${id}") | $(kv NOTES "${id}") |"
    done
  } > "${OUT}/summary.md"
  {
    echo "{\"date\": \"${DATE}\", \"quick\": ${QUICK}, \"steps\": {"
    local first=1
    for id in "${STEPS[@]}"; do
      [ -n "$(kv STATUS "${id}")" ] || continue
      [ "${first}" = 1 ] || echo ","
      first=0
      printf '  "%s": {"status": "%s", "seconds": %s}' "${id}" "$(kv STATUS "${id}")" "$(kv SECS "${id}")"
    done
    echo; echo "}}"
  } > "${OUT}/summary.json"
}

step_compare() {
  write_summary
  local extra=()
  [ -f "${COMPETITORS}" ] && extra+=(--competitors "${COMPETITORS}")
  "${PY}" scripts/bench_compare.py --run-dir "${OUT}" ${extra[@]+"${extra[@]}"}
}

log "bench_all ${DATE} MODEL=${MODEL} quick=${QUICK} skip_image=${SKIP_IMAGE} skip_judge=${SKIP_JUDGE} PREV=${PREV:-нет}"
run_step image step_image
run_step heldout step_heldout
run_step speed step_speed
run_step rubric step_rubric
run_step parity step_parity
run_step numbers step_numbers
run_step release step_release
run_step compare step_compare
write_summary

echo
echo "================ ИТОГ bench_all ${DATE} ================" | tee -a "${LOG}"
FAILS=0
for id in "${STEPS[@]}"; do
  printf '%-8s %-4s %6ss  %s\n' "${id}" "$(kv STATUS "${id}")" "$(kv SECS "${id}")" "$(kv NOTES "${id}")" | tee -a "${LOG}"
  [ "$(kv STATUS "${id}")" = FAIL ] && FAILS=$((FAILS + 1))
done
echo "отчёты: ${OUT}/summary.md, ${OUT}/compare.md, ${OUT}/log.txt" | tee -a "${LOG}"
[ "${FAILS}" = 0 ] || { echo "FAIL: ${FAILS}" | tee -a "${LOG}"; exit 1; }
exit 0

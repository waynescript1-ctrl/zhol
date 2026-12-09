#!/usr/bin/env bash
# Терминал для записи экрана: по шагам, с паузами и цветными заголовками печатает
# настоящие команды и их настоящий вывод (ничего не подставлено).
#   bash scripts/video_terminal.sh            # с паузами, команды «печатаются» по буквам
#   bash scripts/video_terminal.sh --fast     # без пауз и без эффекта печати (проверка, отладка)
#   bash scripts/video_terminal.sh --skip-verify   # без шага make verify (он идёт дольше всего)
#   bash scripts/video_terminal.sh --port 8151     # порт временного сервиса (по умолчанию 8151)
#
# Шаги: 1 make verify · 2 бенч rule на 5 записях · 3 запрос /tutor ru · 4 запрос /tutor kk
#       5 /class/check по примеру класса · 6 конвейер данных на заглушке учителя · 7 ловушки · 8 preflight
# Сервис поднимается здесь же на rule-бэкенде (без модели, без Docker) и гасится при выходе.
# Бенч пишет отчёт и bench_results.json в корень репозитория: скрипт удаляет то, чего там не было.
# Чтобы записать то же на модели, поднимите сервис сами (make docker-run) и задайте
#   VIDEO_URL=http://localhost:8000 bash scripts/video_terminal.sh   — тогда свой сервис не стартует.
set -uo pipefail
cd "$(dirname "$0")/.."

FAST=0; SKIP_VERIFY=0; PORT=8151
while [ $# -gt 0 ]; do
  case "$1" in
    --fast) FAST=1 ;;
    --skip-verify) SKIP_VERIFY=1 ;;
    --port) PORT="${2:?--port N}"; shift ;;
    -h|--help) sed -n 2,14p "$0"; exit 0 ;;
    *) echo "неизвестный флаг: $1"; exit 2 ;;
  esac
  shift
done

export PYTHONUTF8=1 PYTHONIOENCODING=utf-8 TUTOR_BACKEND=rule
unset FEWSHOT_MODE
PY="${PY:-python3}"
"$PY" -c "import sys" >/dev/null 2>&1 || PY=python
"$PY" -c "import sys" >/dev/null 2>&1 || { echo "нужен Python 3.9+"; exit 1; }
export PY

URL="${VIDEO_URL:-http://localhost:$PORT}"
TMP="$(mktemp -d 2>/dev/null || echo "${TMPDIR:-/tmp}/video.$$")"; mkdir -p "$TMP"
PID=""; OWN_SERVER=0

# --- оформление -------------------------------------------------------------
if [ -t 1 ] || [ -n "${FORCE_COLOR:-}" ]; then
  B=$'\e[1m'; DIM=$'\e[2m'; R=$'\e[0m'; CY=$'\e[1;36m'; GR=$'\e[1;32m'; YE=$'\e[1;33m'; MG=$'\e[1;35m'
else B=""; DIM=""; R=""; CY=""; GR=""; YE=""; MG=""; fi

pause() { [ "$FAST" -eq 1 ] || sleep "$1"; }

header() {  # header <номер> <заголовок> <пояснение>
  clear_screen
  printf '%s\n' "${CY}════════════════════════════════════════════════════════════${R}"
  printf '%s\n' "${CY}  ШАГ $1 · $2${R}"
  printf '%s\n' "${DIM}  $3${R}"
  printf '%s\n\n' "${CY}════════════════════════════════════════════════════════════${R}"
  pause 2
}

clear_screen() { [ "$FAST" -eq 1 ] || { [ -t 1 ] && printf '\e[2J\e[H'; } || true; }

typed() {  # печатает команду как набранную руками
  printf '%s' "${GR}\$ ${R}${B}"
  if [ "$FAST" -eq 1 ]; then printf '%s' "$1"
  else
    local s="$1" i
    for ((i = 0; i < ${#s}; i++)); do printf '%s' "${s:i:1}"; sleep 0.018; done
  fi
  printf '%s\n' "${R}"
  pause 0.7
}

run() {  # run <показываемая команда> [<что реально выполнить, если отличается>]
  typed "$1"
  eval "${2:-$1}"
  local rc=$?
  [ "$rc" -eq 0 ] || printf '%s\n' "${YE}(код возврата $rc)${R}"
  return 0
}

say() { printf '%s\n' "${MG}▸ $*${R}"; pause 1.2; }

cleanup() {
  if [ "$OWN_SERVER" -eq 1 ] && [ -n "$PID" ]; then
    kill "$PID" 2>/dev/null
    if command -v taskkill >/dev/null 2>&1; then  # Git Bash: убить и настоящий процесс Windows
      WINPID=$(ps -p "$PID" 2>/dev/null | awk 'NR==2{print $4}')
      [ -n "${WINPID:-}" ] && taskkill //PID "$WINPID" //F >/dev/null 2>&1
    fi
  fi
  rm -rf "$TMP"
  for f in "${NEW_FILES[@]:-}"; do [ -n "$f" ] && rm -rf "$f"; done
}
NEW_FILES=()
trap cleanup EXIT

# --- сервис на rule-бэкенде -------------------------------------------------
if [ -z "${VIDEO_URL:-}" ]; then
  "$PY" -m uvicorn app.server:app --host 127.0.0.1 --port "$PORT" >"$TMP/server.log" 2>&1 &
  PID=$!; OWN_SERVER=1
fi
for _ in $(seq 1 60); do
  curl -sf "$URL/health" >/dev/null 2>&1 && break
  sleep 0.5
done
curl -sf "$URL/health" >/dev/null 2>&1 || { echo "сервис не поднялся: $URL"; cat "$TMP/server.log" 2>/dev/null; exit 1; }

BODY_RU='{"subject": "math", "language": "ru", "task": "Найдите f′(2), если f(x) = (5x − 1)^2.", "correct_answer": "90", "student_answer": "18"}'
BODY_KK='{"subject": "math", "language": "kk", "task": "sin(12x) = 0 теңдеуінің [0; π] кесіндісінде неше түбірі бар?", "correct_answer": "13", "student_answer": "11"}'
JSONTOOL="$PY -m json.tool --no-ensure-ascii"
# проверка защиты: верного ответа нет ни в одном поле (та же функция, что в сервисе)
LEAKCHK="$PY -c \"import sys,json; from app.leak import leaks_answer as L; a=json.load(sys.stdin); c=sys.argv[1]; t=' '.join([a['diagnosis'],*a['hint_steps']]); print('верный ответ', c, 'в разборе:', 'ЕСТЬ' if (L(t,c) or L(a['check_question'],c,'',True)) else 'нет')\""

# --- титул ------------------------------------------------------------------
clear_screen
printf '%s\n' "${CY}  Жол · офлайн-репетитор · терминал${R}"
printf '%s\n' "${DIM}  сервис: $URL · бэкенд rule (шаблонные ответы, без модели)${R}"
pause 2.5

# 1. make verify
if [ "$SKIP_VERIFY" -eq 0 ]; then
  header 1 "Одна команда проверяет всё" "make verify: тесты, цифры, ссылки в docs, бенч, секреты, запреты ТЗ"
  if command -v make >/dev/null 2>&1; then run "make verify" "make verify PY=$PY"
  else run "bash scripts/verify.sh"; fi
  pause 3
fi

# 2. бенч
header 2 "Бенч на данных проверки" "python -m bench.run_bench --limit 5: JSON, утечки, язык, время"
for f in BENCH_REPORT.md reports bench_results.json; do [ -e "$f" ] || NEW_FILES+=("$f"); done
run "python -m bench.run_bench --limit 5 --examples 1" \
    "$PY -m bench.run_bench --limit 5 --examples 1 | grep -v '^Отчёт:'"
pause 3

# 3. ru
header 3 "Разбор по-русски" "POST /tutor: ученик получил 18 вместо верного ответа; ответ не раскрывается"
run "curl -s localhost:$PORT/tutor -H 'Content-Type: application/json' -d '$BODY_RU' | python -m json.tool --no-ensure-ascii" \
    "curl -s $URL/tutor -H 'Content-Type: application/json' -d '$BODY_RU' | $JSONTOOL"
pause 2
say "Защита от утечки: ищем верный ответ в каждом поле"
run "curl -s localhost:$PORT/tutor -H 'Content-Type: application/json' -d '…' | python -c '…leaks_answer…' 90" \
    "curl -s $URL/tutor -H 'Content-Type: application/json' -d '$BODY_RU' | $LEAKCHK 90"
pause 3

# 4. kk
header 4 "Разбор по-казахски" "тот же сервис, запись на kk: ответ на языке записи"
run "curl -s localhost:$PORT/tutor -H 'Content-Type: application/json' -d '$BODY_KK' | python -m json.tool --no-ensure-ascii" \
    "curl -s $URL/tutor -H 'Content-Type: application/json' -d '$BODY_KK' | $JSONTOOL"
pause 2
run "curl -s localhost:$PORT/tutor -H 'Content-Type: application/json' -d '…' | python -c '…leaks_answer…' 13" \
    "curl -s $URL/tutor -H 'Content-Type: application/json' -d '$BODY_KK' | $LEAKCHK 13"
pause 3

# 5. класс
header 5 "Кабинет учителя: целый класс одним запросом" "POST /class/check на web/teacher.demo.csv: кому нужна поддержка"
SUMMARY="$PY -c \"import sys,json; s=json.load(sys.stdin)['summary']; print(json.dumps({k: s[k] for k in ('total','checked','correct','needs_help')}, ensure_ascii=False, indent=2)); [print(x['key'], 'верных', x['correct'], 'из', x['total']) for x in s['students']]\""
run "curl -s -X POST localhost:$PORT/class/check -H 'Content-Type: text/csv' --data-binary @web/teacher.demo.csv | python -c '…summary…'" \
    "curl -s -X POST $URL/class/check -H 'Content-Type: text/csv' --data-binary @web/teacher.demo.csv | $SUMMARY"
say "Та же сводка в браузере: $URL/web/teacher.html"
pause 3

# 6. конвейер данных
header 6 "Конвейер обучающих разборов" "задачи → модель-учитель → фильтры (формат, длина, утечка, язык, стиль); здесь на заглушке учителя"
run "python data/synth/check_pipeline.py" "$PY data/synth/check_pipeline.py 2>&1 | grep -E '^(задач|итог:|OK)' | cut -c1-110"
pause 3

# 7. ловушки
header 7 "Ловушки: плохой ответ модели и плохой запрос" "утечка, чужой язык, битый формат, мусорный ввод — сервис всё равно отвечает по ТЗ"
run "pytest tests/traps -q" "$PY -m pytest tests/traps -q -p no:cacheprovider 2>&1 | tail -6"
pause 3

# 8. preflight
header 8 "Проверка перед показом" "scripts/preflight.py: /health, /tutor ru и kk, /class/check, страница без внешних ссылок"
run "python scripts/preflight.py --url http://localhost:$PORT" "$PY scripts/preflight.py --url $URL"
pause 3

printf '\n%s\n' "${GR}Готово.${R}"

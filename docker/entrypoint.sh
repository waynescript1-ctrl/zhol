#!/usr/bin/env bash
# Запускает llama-server с моделью и HTTP-сервис репетитора на порту 8000.
# Если llama-server не поднялся при старте — понятная ошибка в stderr и ненулевой код
# (сервис с одним запасным ответом не запускаем).
#
# Параметры llama-server (умолчания — в scripts/llama_server_args.sh, общем с Kaggle-ноутбуком):
#   LLAMA_THREADS=min(4, доступные ядра)  LLAMA_CTX=2048  LLAMA_PARALLEL=1  LLAMA_EXTRA=""
#   LLAMA_WAIT=60    — сколько секунд ждать загрузку модели
#   LLAMA_WARMUP=1   — прогрев: 2 коротких запроса (ru, kk) до запуска сервиса; 0 — выключить
#   LLAMA_WARMUP_TIMEOUT=15 — таймаут одного запроса прогрева, секунды
#
# Надзор во время работы: если llama-server умер, entrypoint запускает его снова с теми же флагами
# и ждёт /health (до LLAMA_WAIT с). Сервис в это время ждёт готовности и повторяет запрос
# (app/server.py). Перезапусков не больше LLAMA_RESTART_MAX за LLAMA_RESTART_WINDOW секунд
# (умолчания 5 и 600); сверх лимита — ждём, пока старый перезапуск выйдет из окна, а сервис
# отвечает запасным текстом. Всё пишется в stderr. Завершился сам сервис — контейнер выходит с его кодом.
#   LLAMA_POLL=0.5   — шаг проверки процесса и /health, секунды
#   TUTOR_SERVICE_CMD — команда вместо uvicorn (для теста надзора с поддельным llama-server)
set -euo pipefail

: "${LLAMA_CTX:=2048}" "${LLAMA_PARALLEL:=1}" "${LLAMA_EXTRA:=}"
: "${LLAMA_WAIT:=60}" "${LLAMA_POLL:=0.5}"
: "${LLAMA_RESTART_MAX:=5}" "${LLAMA_RESTART_WINDOW:=600}"
export LLAMA_CTX LLAMA_PARALLEL LLAMA_EXTRA

fail() {
  echo "ОШИБКА запуска: $*" >&2
  exit 1
}

if [ ! -f "${MODEL_PATH}" ]; then
  if [ -n "${BASE_MODEL_PATH:-}" ] && [ -f "${BASE_MODEL_PATH}" ]; then
    {
      echo "################################################################################"
      echo "# ВНИМАНИЕ: models/model.gguf нет — запущена базовая модель без дообучения."
      echo "# Скачайте model.gguf из релиза в models/ и пересоберите образ."
      echo "# Ожидался файл: ${MODEL_PATH}; запущен: ${BASE_MODEL_PATH}"
      echo "################################################################################"
    } >&2
    MODEL_PATH="${BASE_MODEL_PATH}"
  else
    fail "нет модели ${MODEL_PATH}: положите GGUF-файл в models/model.gguf (см. README)"
  fi
fi

LLAMA_BIN="${LLAMA_BIN:-/app/llama-server}"
command -v "${LLAMA_BIN}" >/dev/null 2>&1 || LLAMA_BIN="$(command -v llama-server || true)"
[ -n "${LLAMA_BIN}" ] || fail "не найден llama-server"

ARGS_SH="${LLAMA_ARGS_SH:-/srv/tutor/scripts/llama_server_args.sh}"
[ -f "${ARGS_SH}" ] || ARGS_SH="$(dirname "$0")/../scripts/llama_server_args.sh"
# shellcheck source=../scripts/llama_server_args.sh
source "${ARGS_SH}"
# потоки: 4, но не больше ядер контейнера (cpuset и квота --cpus) — без переподписки
: "${LLAMA_THREADS:=$(llama_default_threads)}"
export LLAMA_THREADS
HEALTH_URL="http://${LLAMA_SERVER_HOST}:${LLAMA_SERVER_PORT}/health"

start_llama() {
  # shellcheck disable=SC2046 — флаги намеренно разбиваются на слова
  "${LLAMA_BIN}" -m "${MODEL_PATH}" $(llama_server_args) &
  LLAMA_PID=$!
  LLAMA_REAPED=0
}

# код завершения умершего llama-server в LLAMA_CODE (wait — один раз на процесс)
reap_llama() {
  if [ "${LLAMA_REAPED}" = 0 ]; then
    LLAMA_CODE=0
    wait "${LLAMA_PID}" 2>/dev/null || LLAMA_CODE=$?
    LLAMA_REAPED=1
  fi
}

# Ждёт /health до LLAMA_WAIT секунд. Код: 0 — готов, 1 — процесс завершился (код в LLAMA_CODE),
# 2 — не ответил вовремя.
wait_llama_ready() {
  local deadline=$(( SECONDS + LLAMA_WAIT ))
  while [ "${SECONDS}" -lt "${deadline}" ]; do
    if ! kill -0 "${LLAMA_PID}" 2>/dev/null; then
      reap_llama
      return 1
    fi
    if curl -sf --max-time 2 "${HEALTH_URL}" >/dev/null 2>&1; then
      return 0
    fi
    sleep "${LLAMA_POLL}"
  done
  return 2
}

start_llama
# ждём, пока модель загрузится (лимит по ТЗ — 60 секунд)
rc=0
wait_llama_ready || rc=$?
if [ "${rc}" = 1 ]; then
  fail "llama-server завершился с кодом ${LLAMA_CODE} при загрузке ${MODEL_PATH} (повреждённая модель или нехватка памяти?)"
elif [ "${rc}" != 0 ]; then
  kill "${LLAMA_PID}" 2>/dev/null || true
  fail "llama-server не ответил на ${HEALTH_URL} за ${LLAMA_WAIT} с (модель ${MODEL_PATH})"
fi
echo "llama-server готов: ${MODEL_PATH}, флаги: $(llama_server_args)" >&2

# прогрев: первые запросы платят за холодный старт (страницы mmap, кэши), поэтому делаем их
# до запуска сервиса: /health сервиса отвечает только после прогрева. Ошибка прогрева не мешает старту.
warmup() {
  local t0=${SECONDS} lang text
  for lang in ru kk; do
    case "${lang}" in
      ru) text="Сколько будет 2+3?" ;;
      *) text="2+3 неше болады?" ;;
    esac
    curl -s -o /dev/null --max-time "${LLAMA_WARMUP_TIMEOUT:-15}" \
      -H 'Content-Type: application/json' \
      -d "{\"messages\":[{\"role\":\"user\",\"content\":\"${text}\"}],\"max_tokens\":8,\"temperature\":0,\"chat_template_kwargs\":{\"enable_thinking\":false}}" \
      "http://${LLAMA_SERVER_HOST}:${LLAMA_SERVER_PORT}/v1/chat/completions" \
      || echo "прогрев (${lang}): запрос не удался, продолжаю" >&2
  done
  echo "прогрев модели занял $(( SECONDS - t0 )) с" >&2
}
if [ "${LLAMA_WARMUP:-1}" != 0 ]; then
  warmup || echo "прогрев не удался, продолжаю" >&2
fi

# Сервис — в фоне: entrypoint остаётся родителем llama-server и может его перезапустить.
SERVICE_PID=""
stop_all() {
  kill -TERM "${SERVICE_PID}" "${LLAMA_PID}" 2>/dev/null || true
  wait 2>/dev/null || true
  exit 143
}
trap stop_all TERM INT

if [ -n "${TUTOR_SERVICE_CMD:-}" ]; then
  bash -c "${TUTOR_SERVICE_CMD}" &
else
  python3 -m uvicorn app.server:app --host 0.0.0.0 --port 8000 &
fi
SERVICE_PID=$!

# Перезапуск llama-server с теми же флагами; не чаще LLAMA_RESTART_MAX раз за LLAMA_RESTART_WINDOW с.
restarts=()   # SECONDS недавних перезапусков
limit_logged=0
supervise_llama() {
  local recent=() t rc t0
  reap_llama
  for t in ${restarts[@]+"${restarts[@]}"}; do
    if [ $(( SECONDS - t )) -lt "${LLAMA_RESTART_WINDOW}" ]; then
      recent+=("${t}")
    fi
  done
  restarts=(${recent[@]+"${recent[@]}"})
  if [ "${#restarts[@]}" -ge "${LLAMA_RESTART_MAX}" ]; then
    if [ "${limit_logged}" = 0 ]; then
      echo "llama-server завершился (код ${LLAMA_CODE}); лимит ${LLAMA_RESTART_MAX} перезапусков за ${LLAMA_RESTART_WINDOW} с исчерпан, следующий через $(( LLAMA_RESTART_WINDOW - (SECONDS - restarts[0]) )) с, до тех пор запасные ответы" >&2
      limit_logged=1
    fi
    return 0
  fi
  limit_logged=0
  restarts+=("${SECONDS}")
  echo "llama-server завершился (код ${LLAMA_CODE}), перезапуск ${#restarts[@]}/${LLAMA_RESTART_MAX} за ${LLAMA_RESTART_WINDOW} с" >&2
  t0=${SECONDS}
  start_llama
  rc=0
  wait_llama_ready || rc=$?
  if [ "${rc}" = 0 ]; then
    echo "llama-server снова готов за $(( SECONDS - t0 )) с" >&2
  elif [ "${rc}" = 1 ]; then
    echo "llama-server после перезапуска завершился с кодом ${LLAMA_CODE}" >&2
  else
    echo "llama-server после перезапуска не ответил на ${HEALTH_URL} за ${LLAMA_WAIT} с, останавливаю его" >&2
    kill -9 "${LLAMA_PID}" 2>/dev/null || true
  fi
}

while :; do
  if ! kill -0 "${SERVICE_PID}" 2>/dev/null; then
    code=0
    wait "${SERVICE_PID}" || code=$?
    echo "сервис завершился с кодом ${code}, останавливаю llama-server" >&2
    kill "${LLAMA_PID}" 2>/dev/null || true
    exit "${code}"
  fi
  if ! kill -0 "${LLAMA_PID}" 2>/dev/null; then
    supervise_llama
  fi
  # sleep в фоне + wait: сигнал остановки обрабатывается сразу, а не после sleep
  sleep "${LLAMA_POLL}" &
  wait $! 2>/dev/null || true
done

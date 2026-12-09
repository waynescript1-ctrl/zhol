#!/usr/bin/env bash
# Запускает llama-server с моделью и HTTP-сервис репетитора на порту 8000.
# Если llama-server не поднялся или упал — понятная ошибка в stderr и ненулевой код
# (сервис с одним запасным ответом не запускаем).
#
# Параметры llama-server (умолчания — в scripts/llama_server_args.sh, общем с Kaggle-ноутбуком):
#   LLAMA_THREADS=min(4, доступные ядра)  LLAMA_CTX=2048  LLAMA_PARALLEL=1  LLAMA_EXTRA=""
#   LLAMA_WAIT=60    — сколько секунд ждать загрузку модели
#   LLAMA_WARMUP=1   — прогрев: 2 коротких запроса (ru, kk) до запуска сервиса; 0 — выключить
#   LLAMA_WARMUP_TIMEOUT=15 — таймаут одного запроса прогрева, секунды
set -euo pipefail

: "${LLAMA_CTX:=2048}" "${LLAMA_PARALLEL:=1}" "${LLAMA_EXTRA:=}"
: "${LLAMA_WAIT:=60}"
export LLAMA_CTX LLAMA_PARALLEL LLAMA_EXTRA

fail() {
  echo "ОШИБКА запуска: $*" >&2
  exit 1
}

if [ ! -f "${MODEL_PATH}" ]; then
  if [ -n "${BASE_MODEL_PATH:-}" ] && [ -f "${BASE_MODEL_PATH}" ]; then
    echo "Нет ${MODEL_PATH} — запускаю базовую модель без дообучения (${BASE_MODEL_PATH})" >&2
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

# shellcheck disable=SC2046 — флаги намеренно разбиваются на слова
"${LLAMA_BIN}" -m "${MODEL_PATH}" $(llama_server_args) &
LLAMA_PID=$!
HEALTH_URL="http://${LLAMA_SERVER_HOST}:${LLAMA_SERVER_PORT}/health"

# ждём, пока модель загрузится (лимит по ТЗ — 60 секунд)
ready=0
for _ in $(seq 1 "${LLAMA_WAIT}"); do
  if ! kill -0 "${LLAMA_PID}" 2>/dev/null; then
    code=0
    wait "${LLAMA_PID}" || code=$?
    fail "llama-server завершился с кодом ${code} при загрузке ${MODEL_PATH} (повреждённая модель или нехватка памяти?)"
  fi
  if curl -sf "${HEALTH_URL}" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done

if [ "${ready}" != 1 ]; then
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

exec python3 -m uvicorn app.server:app --host 0.0.0.0 --port 8000

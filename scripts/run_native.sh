#!/usr/bin/env bash
# Запуск репетитора без Docker (macOS, Linux, Git Bash на Windows):
#   llama-server с моделью + сервис на http://localhost:8000. Ctrl+C гасит оба процесса.
#
# Нужно: llama-server (в PATH или путь в LLAMA_SERVER), Python с `pip install -r requirements.txt`,
# модель в models/model.gguf (или путь в MODEL_PATH).
# Флаги llama-server — те же, что в образе (scripts/llama_server_args.sh).
#   LLAMA_SERVER=/path/to/llama-server  MODEL_PATH=...  PORT=8000  HOST=127.0.0.1  PY=python3  LLAMA_WAIT=60
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

fail() {
  echo "ОШИБКА запуска: $*" >&2
  exit 1
}

MODEL_PATH="${MODEL_PATH:-${ROOT}/models/model.gguf}"
[ -f "${MODEL_PATH}" ] || fail "нет модели ${MODEL_PATH}: положите GGUF-файл в models/model.gguf (см. README)"

LLAMA_BIN="${LLAMA_SERVER:-}"
if [ -z "${LLAMA_BIN}" ]; then
  LLAMA_BIN="$(command -v llama-server 2>/dev/null || command -v llama-server.exe 2>/dev/null || true)"
fi
[ -n "${LLAMA_BIN}" ] && [ -x "${LLAMA_BIN}" ] || \
  fail "не найден llama-server: добавьте его в PATH или укажите LLAMA_SERVER=/путь/к/llama-server"

if [ -z "${PY:-}" ]; then
  # берём первый Python, который реально запускается (на Windows python3 бывает заглушкой Store)
  for c in python3 python py; do
    if command -v "${c}" >/dev/null 2>&1 && "${c}" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
      PY="$(command -v "${c}")"
      break
    fi
  done
fi
[ -n "${PY:-}" ] || fail "не найден Python 3.9+ (или укажите PY=/путь/к/python)"
"${PY}" -c 'import uvicorn, fastapi' >/dev/null 2>&1 || fail "в ${PY} нет uvicorn/fastapi: pip install -r requirements.txt"

PORT="${PORT:-8000}"
HOST="${HOST:-127.0.0.1}"   # 0.0.0.0 — открыть для других устройств в сети
: "${LLAMA_WAIT:=60}" "${LLAMA_CTX:=2048}" "${LLAMA_PARALLEL:=1}" "${LLAMA_EXTRA:=}"
# shellcheck source=llama_server_args.sh
source "${ROOT}/scripts/llama_server_args.sh"
: "${LLAMA_THREADS:=$(llama_default_threads)}"
export LLAMA_THREADS LLAMA_CTX LLAMA_PARALLEL LLAMA_EXTRA
export TUTOR_BACKEND="${TUTOR_BACKEND:-llamacpp}"
export LLAMA_URL="${LLAMA_URL:-http://${LLAMA_SERVER_HOST}:${LLAMA_SERVER_PORT}}"
export FEWSHOT_K="${FEWSHOT_K:-1}"   # как в образе (Dockerfile)
export FEWSHOT_MODE="${FEWSHOT_MODE:-lookup}"
export TUTOR_REF_LOOKUP="${TUTOR_REF_LOOKUP:-1}"
export TUTOR_REF_FIELDS="${TUTOR_REF_FIELDS-check}"

LLAMA_PID=""
API_PID=""
cleanup() {
  trap - INT TERM EXIT
  [ -n "${API_PID}" ] && kill "${API_PID}" 2>/dev/null || true
  [ -n "${LLAMA_PID}" ] && kill "${LLAMA_PID}" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM

health_ok() {
  if command -v curl >/dev/null 2>&1; then
    curl -sf "$1" >/dev/null 2>&1
  else
    "${PY}" -c "import sys,urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2)" "$1" >/dev/null 2>&1
  fi
}

# shellcheck disable=SC2046 — флаги намеренно разбиваются на слова
"${LLAMA_BIN}" -m "${MODEL_PATH}" $(llama_server_args) &
LLAMA_PID=$!
HEALTH_URL="http://${LLAMA_SERVER_HOST}:${LLAMA_SERVER_PORT}/health"

ready=0
for _ in $(seq 1 "${LLAMA_WAIT}"); do
  kill -0 "${LLAMA_PID}" 2>/dev/null || fail "llama-server завершился при загрузке ${MODEL_PATH}"
  if health_ok "${HEALTH_URL}"; then ready=1; break; fi
  sleep 1
done
[ "${ready}" = 1 ] || fail "llama-server не ответил на ${HEALTH_URL} за ${LLAMA_WAIT} с"
echo "llama-server готов: ${MODEL_PATH}, флаги: $(llama_server_args)" >&2

"${PY}" -m uvicorn app.server:app --host "${HOST}" --port "${PORT}" &
API_PID=$!
echo "Репетитор: http://localhost:${PORT}  (Ctrl+C — остановить)" >&2

# выходим, как только завершится любой из двух процессов; cleanup гасит второй
while kill -0 "${LLAMA_PID}" 2>/dev/null && kill -0 "${API_PID}" 2>/dev/null; do
  sleep 1
done
fail "один из процессов завершился (llama-server или сервис), останавливаю оба"

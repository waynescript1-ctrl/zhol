#!/usr/bin/env bash
# Общая строка флагов llama-server: образ (docker/entrypoint.sh) и Kaggle-ноутбук
# должны запускать модель одинаково. Менять флаги только здесь.
#
# Использование:
#   source scripts/llama_server_args.sh
#   "${LLAMA_BIN}" -m "${MODEL_PATH}" $(llama_server_args) &
# или из любой оболочки: scripts/llama_server_args.sh   (печатает флаги)
LLAMA_SERVER_HOST="${LLAMA_SERVER_HOST:-127.0.0.1}"
LLAMA_SERVER_PORT="${LLAMA_SERVER_PORT:-8081}"

llama_server_args() {
  echo "--host ${LLAMA_SERVER_HOST} --port ${LLAMA_SERVER_PORT} -t ${LLAMA_THREADS:-4} -c ${LLAMA_CTX:-2048} -np ${LLAMA_PARALLEL:-1} --log-disable ${LLAMA_EXTRA:-}"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  llama_server_args
fi

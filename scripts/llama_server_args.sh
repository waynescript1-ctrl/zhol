#!/usr/bin/env bash
# Общая строка флагов llama-server: образ (docker/entrypoint.sh), запуск без Docker
# (scripts/run_native.sh, scripts/run_native.ps1) и Kaggle-ноутбук должны запускать
# модель одинаково. Менять флаги только здесь.
#
# Использование:
#   source scripts/llama_server_args.sh
#   "${LLAMA_BIN}" -m "${MODEL_PATH}" $(llama_server_args) &
# или из любой оболочки: scripts/llama_server_args.sh   (печатает флаги)
LLAMA_SERVER_HOST="${LLAMA_SERVER_HOST:-127.0.0.1}"
LLAMA_SERVER_PORT="${LLAMA_SERVER_PORT:-8081}"

# Потоки по умолчанию: 4, но не больше доступных ядер, чтобы не было переподписки.
# Учитываются и привязка к ядрам (nproc видит --cpuset-cpus), и квота cgroup v2
# (--cpus=N пишет "N*100000 100000" в cpu.max; nproc её не видит).
LLAMA_CPU_MAX_FILE="${LLAMA_CPU_MAX_FILE:-/sys/fs/cgroup/cpu.max}"

llama_default_threads() {
  local want=4 n quota period q
  n="$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo "${want}")"
  case "${n}" in ''|*[!0-9]*) n="${want}" ;; esac
  [ "${n}" -lt "${want}" ] && want="${n}"
  if [ -r "${LLAMA_CPU_MAX_FILE}" ]; then
    read -r quota period < "${LLAMA_CPU_MAX_FILE}" || true
    case "${quota}:${period}" in
      max:*|:*|*:) ;;
      *[!0-9:]*) ;;
      *)
        if [ "${period}" -gt 0 ]; then
          q=$(( (quota + period - 1) / period ))   # округление вверх: --cpus=1.5 -> 2
          [ "${q}" -ge 1 ] && [ "${q}" -lt "${want}" ] && want="${q}"
        fi
        ;;
    esac
  fi
  [ "${want}" -ge 1 ] || want=1
  echo "${want}"
}

# --cache-ram (llama.cpp b13075, common/arg.cpp): предел RAM под кэш промптов в МиБ.
# Умолчание в этой версии — 8192 МиБ (common.h: cache_ram_mib = 8192), то есть весь лимит
# контейнера 8 ГБ; при длинной серии разных промптов кэш мог бы вытеснить модель из памяти.
# 256 МиБ хватает: общий префикс (системный промпт) остаётся в слоте.
LLAMA_CACHE_RAM="${LLAMA_CACHE_RAM:-256}"

# Замер 10.12 (4 потока, data/check.csv, варианты вперемежку на одних задачах): половина времени
# ответа — обработка промпта (~285 новых токенов, ~4 мс/токен), из них ~180 — опорный разбор.
# Общий префикс между запросами переиспользуется (64 из 76 токенов системной части).
# Флаги не ускоряют: -fa on — промпт на ~2 % медленнее; --cache-ram 0 и -cms 0 — без разницы;
# -b/-ub не меняли: весь промпт и так входит в один ubatch (512).

llama_server_args() {
  echo "--host ${LLAMA_SERVER_HOST} --port ${LLAMA_SERVER_PORT} -t ${LLAMA_THREADS:-$(llama_default_threads)} -c ${LLAMA_CTX:-2048} -np ${LLAMA_PARALLEL:-1} --cache-ram ${LLAMA_CACHE_RAM} --log-disable ${LLAMA_EXTRA:-}"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  llama_server_args
fi

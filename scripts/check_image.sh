#!/usr/bin/env bash
# Проверка образа так, как его будут запускать: сборка с нуля, размер, старт в внутренней
# сети без интернета с лимитами 4 CPU / 8 ГБ / read-only, время до /health, запись вне /tmp,
# полный бенч из контейнера-клиента в той же сети и замер скорости.
#
#   make check-image                 # полный прогон
#   LIMIT=10 make check-image        # отладка: только 10 записей
#   IMAGE=ai-tutor:dev NO_CACHE=0    # свой тег; NO_CACHE=0 — собрать с кэшем (для отладки)
#
# Результат: BENCH_REPORT.md и bench_results.json в корне репозитория, reports/speed.json.
set -uo pipefail
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'   # Git Bash не должен менять пути в аргументах docker

cd "$(dirname "$0")/.."
IMAGE="${IMAGE:-ai-tutor:check}"
NET="${NET:-evalnet}"
LIMIT="${LIMIT:-}"
NO_CACHE="${NO_CACHE:-1}"
MAX_SIZE_GB=10
MAX_START_S=60
SERVER="tutor-eval-$$"
CLIENT="tutor-client-$$"
FAILS=()

fail() { echo "ПРОВАЛ: $*" >&2; FAILS+=("$*"); }
die()  { echo "ОШИБКА: $*" >&2; exit 1; }
now_ms() {
  local t; t=$(date +%s%3N 2>/dev/null)
  case "$t" in
    *[!0-9]*|"") python3 -c 'import time; print(int(time.time() * 1000))' 2>/dev/null || echo $(( $(date +%s) * 1000 )) ;;
    *) echo "$t" ;;
  esac
}
cleanup() { docker rm -f "$SERVER" "$CLIENT" >/dev/null 2>&1 || true; }
trap cleanup EXIT

command -v docker >/dev/null || die "docker не найден"
docker info >/dev/null 2>&1 || die "docker не запущен"
[ -f models/model.gguf ] || die "нет models/model.gguf (скачайте из релиза или соберите в ноутбуке)"
[ -f data/check.csv ] || die "нет data/check.csv"
if command -v sha256sum >/dev/null; then MODEL_SHA=$(sha256sum models/model.gguf | cut -d' ' -f1)
else MODEL_SHA=$(shasum -a 256 models/model.gguf | cut -d' ' -f1); fi

# 1. сборка с нуля
echo "== 1/7 сборка образа ${IMAGE}"
BUILD_FLAGS=()
[ "$NO_CACHE" = 1 ] && BUILD_FLAGS+=(--no-cache)
docker build ${BUILD_FLAGS[@]+"${BUILD_FLAGS[@]}"} -t "$IMAGE" . || die "docker build не прошёл"

# 2. размер
echo "== 2/7 размер"
SIZE_B=$(docker image inspect -f '{{.Size}}' "$IMAGE")
SIZE_GB=$(awk -v b="$SIZE_B" 'BEGIN{printf "%.2f", b/1073741824}')
echo "размер: ${SIZE_GB} ГБ (лимит ${MAX_SIZE_GB})"
awk -v b="$SIZE_B" -v m="$MAX_SIZE_GB" 'BEGIN{exit !(b/1073741824 <= m)}' || fail "размер ${SIZE_GB} ГБ больше ${MAX_SIZE_GB} ГБ"

# 3. внутренняя сеть
echo "== 3/7 сеть ${NET} (internal)"
if docker network inspect "$NET" >/dev/null 2>&1; then
  [ "$(docker network inspect -f '{{.Internal}}' "$NET")" = true ] || die "сеть ${NET} есть, но не internal"
else
  docker network create --internal "$NET" >/dev/null || die "не удалось создать сеть ${NET}"
fi

# 4. запуск как при оценке и время до /health
echo "== 4/7 запуск и ожидание /health"
cleanup
T0=$(now_ms)
docker run -d --name "$SERVER" --network="$NET" --cpuset-cpus=0-3 --cpus=4 \
  --memory=8g --memory-swap=8g --read-only --tmpfs /tmp:size=512m "$IMAGE" >/dev/null \
  || die "контейнер не запустился"
# клиент: тот же образ, та же internal-сеть (без выхода наружу); entrypoint заменён на sleep
docker run -d --name "$CLIENT" --network="$NET" --entrypoint sleep "$IMAGE" 3600 >/dev/null \
  || die "клиент не запустился"
START_S=""
while :; do
  if [ "$(docker inspect -f '{{.State.Running}}' "$SERVER" 2>/dev/null)" != true ]; then
    echo "--- логи сервера ---"; docker logs "$SERVER" 2>&1 | tail -20
    die "контейнер завершился до готовности /health"
  fi
  if docker exec "$CLIENT" python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://${SERVER}:8000/health',timeout=2).status==200 else 1)" >/dev/null 2>&1; then
    START_S=$(awk -v a="$T0" -v b="$(now_ms)" 'BEGIN{printf "%.1f",(b-a)/1000}'); break
  fi
  if [ $(( $(now_ms) - T0 )) -gt $(( (MAX_START_S + 60) * 1000 )) ]; then
    docker logs "$SERVER" 2>&1 | tail -20; die "/health не ответил за $((MAX_START_S + 60)) с"
  fi
  sleep 0.5
done
echo "готов за ${START_S} с (лимит ${MAX_START_S})"
awk -v s="$START_S" -v m="$MAX_START_S" 'BEGIN{exit !(s<=m)}' || fail "старт ${START_S} с больше ${MAX_START_S} с"

# 5. сеть наружу закрыта
echo "== 5/7 проверка изоляции сети"
if docker exec "$CLIENT" python3 -c "import urllib.request; urllib.request.urlopen('http://1.1.1.1',timeout=4)" >/dev/null 2>&1; then
  fail "из сети ${NET} есть выход в интернет"
else echo "выхода в интернет нет"; fi

# 6. бенч из клиента
echo "== 6/7 бенч${LIMIT:+ (--limit $LIMIT)}"
docker exec "$CLIENT" mkdir -p /srv/tutor/bench /srv/tutor/data /srv/tutor/reports
docker cp bench/. "$CLIENT:/srv/tutor/bench/" || die "не скопирован bench/"
docker cp data/check.csv "$CLIENT:/srv/tutor/data/check.csv" || die "не скопирован data/check.csv"
BENCH_ARGS=(--url "http://${SERVER}:8000" --csv data/check.csv)
[ -n "$LIMIT" ] && BENCH_ARGS+=(--limit "$LIMIT")
docker exec -w /srv/tutor -e PYTHONPATH=/srv/tutor "$CLIENT" python3 -m bench.run_bench "${BENCH_ARGS[@]}" || fail "bench.run_bench завершился с ошибкой"
docker cp "$CLIENT:/srv/tutor/BENCH_REPORT.md" BENCH_REPORT.md || fail "нет BENCH_REPORT.md"
# в контейнере нет git: репозиторий и коммит образа дописываются здесь, из клона, где собран образ
REPO_URL="$(git config --get remote.origin.url 2>/dev/null || true)"
REPO_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || true)"
if [ -n "$REPO_COMMIT" ]; then
  sed -i "s#^| Репозиторий | — |#| Репозиторий | ${REPO_URL:-—} |#; s#^| Коммит | \`—\` |#| Коммит | \`${REPO_COMMIT}\` (образ собран из этого коммита) |#" BENCH_REPORT.md
fi
docker cp "$CLIENT:/srv/tutor/bench_results.json" bench_results.json || fail "нет bench_results.json"

# 7. скорость (внутри сервера: нужен llama-server на 127.0.0.1:8081) и записи вне /tmp
echo "== 7/7 скорость"
mkdir -p reports
SPEED_ARGS=(--csv /tmp/check.csv --json /tmp/speed.json)
[ -n "$LIMIT" ] && SPEED_ARGS+=(--limit "$LIMIT")
docker exec -i "$SERVER" sh -c 'cat > /tmp/speed.py' < bench/speed.py
docker exec -i "$SERVER" sh -c 'cat > /tmp/check.csv' < data/check.csv
docker exec -w /srv/tutor "$SERVER" python3 /tmp/speed.py "${SPEED_ARGS[@]}" || fail "bench/speed.py завершился с ошибкой"
docker exec "$SERVER" cat /tmp/speed.json > reports/speed.json 2>/dev/null || fail "нет speed.json"

echo "== записи вне /tmp"
DIFF=$(docker diff "$SERVER" | grep -v -E '^[A-Z] /tmp(/|$)' || true)
if [ -n "$DIFF" ]; then fail "изменения файловой системы вне /tmp"; echo "$DIFF" >&2; else echo "записей вне /tmp нет"; fi
if docker logs "$SERVER" 2>&1 | grep -qi "read-only file system"; then fail "в логах ошибки записи (read-only file system)"; fi

# сводка (JSON разбирает python внутри клиента: на хосте Python не нужен)
SUMMARY=$(docker exec -i "$CLIENT" python3 -c '
import json,sys
b=json.load(open("/srv/tutor/bench_results.json"))["metrics"]
try:
    s=json.load(sys.stdin)["summary"]; s=(s.get("model") if (s.get("model") or {}).get("records") else None) or s.get("passed") or s.get("all") or {}
except Exception: s={}
p=lambda x:"%.1f%%"%(100*x)
print("json_ok=%s leak=%s lang_ok=%s fallback=%s avg=%.2f p95=%.2f n=%d"%(p(b["json_ok"]),p(b["leak"]),p(b["lang_ok"]),p(b["fallback"]),b["latency_avg_s"],b["latency_p95_s"],b["records"]))
print("tok/s median=%s latency median=%s (ответы модели без X-Tutor-Fallback: n=%s)"%(("%.2f"%s["tok_per_s_median"]) if "tok_per_s_median" in s else "нет", ("%.2f"%s["latency_median_s"]) if "latency_median_s" in s else "нет", s.get("records","?")))
' < reports/speed.json 2>/dev/null)
L1=$(echo "$SUMMARY" | sed -n 1p); L2=$(echo "$SUMMARY" | sed -n 2p)
AVG=$(echo "$L1" | sed -n 's/.*avg=\([0-9.]*\).*/\1/p')
if [ -n "$AVG" ] && ! awk -v a="$AVG" 'BEGIN{exit !(a<=10)}'; then fail "среднее время ответа ${AVG} с больше 10 с"; fi

echo
echo "================ СВОДКА ================"
echo "образ:            ${IMAGE}"
echo "размер:           ${SIZE_GB} ГБ (лимит ${MAX_SIZE_GB})"
echo "старт до /health: ${START_S} с (лимит ${MAX_START_S})"
echo "бенч:             ${L1:-нет данных}"
echo "скорость:         ${L2:-нет данных}"
echo "sha256 модели:    ${MODEL_SHA}"
echo "отчёты:           BENCH_REPORT.md, bench_results.json, reports/speed.json"
if [ ${#FAILS[@]} -gt 0 ]; then
  echo "ИТОГ: НЕ ПРОЙДЕНО (${#FAILS[@]}):"; printf '  - %s\n' "${FAILS[@]}"; exit 1
fi
echo "ИТОГ: всё в порядке"

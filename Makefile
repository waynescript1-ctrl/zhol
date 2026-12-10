IMAGE ?= ai-tutor:dev
PORT ?= 8000
PY ?= $(shell command -v python3 >/dev/null 2>&1 && python3 -c "" 2>/dev/null && echo python3 || echo python)
# базовый образ мультиархитектурный (amd64, arm64): платформа по умолчанию — хоста; явный выбор: make docker-build PLATFORM=linux/arm64
PLATFORM ?=
DOCKER_PLATFORM_FLAG = $(if $(PLATFORM),--platform $(PLATFORM))

.PHONY: preflight numbers install bench speed serve run-native docker-build docker-run docker-run-offline docker-bench check check-image gguf verify release-check course course-check lang-audit final-recipe bench-all trim-vocab compare

install:            ## зависимости сервиса
	$(PY) -m pip install -r requirements.txt

bench:              ## метрики и отчёт BENCH_REPORT.md на data/check.csv (бэкенд из TUTOR_BACKEND, по умолчанию rule)
	$(PY) -m bench.run_bench --csv data/check.csv --examples 3

speed:              ## скорость в ток/с (как официальная метрика) против запущенного сервиса и llama-server
	$(PY) -m bench.speed --url http://localhost:8000 --llama-url http://127.0.0.1:8081

serve:              ## сервис локально на :8000
	$(PY) -m uvicorn app.server:app --host 0.0.0.0 --port 8000

run-native:         ## без Docker: llama-server из PATH или LLAMA_SERVER + сервис на :8000 (models/model.gguf)
	bash scripts/run_native.sh

docker-build:       ## собрать образ решения (нужен models/model.gguf)
	docker build $(DOCKER_PLATFORM_FLAG) -t $(IMAGE) .

docker-run:         ## запустить образ с лимитами оценки: 4 CPU, 8 ГБ, read-only, наружу порт PORT (8000)
	docker run --rm $(DOCKER_PLATFORM_FLAG) --cpus=4 --cpuset-cpus=0-3 --memory=8g --memory-swap=8g --read-only --tmpfs /tmp:size=512m -p $(PORT):8000 $(IMAGE)

docker-run-offline: ## тот же запуск совсем без сети (--network none): видно, что образ стартует без сети; порт наружу при этом не пробрасывается, запросы — make check-image
	docker run --rm $(DOCKER_PLATFORM_FLAG) --network none --cpus=4 --cpuset-cpus=0-3 --memory=8g --memory-swap=8g --read-only --tmpfs /tmp:size=512m $(IMAGE)

docker-bench:       ## прогнать бенч против запущенного образа
	$(PY) -m bench.run_bench --url http://localhost:8000 --csv data/check.csv

check:              ## быстрая проверка, что всё на месте
	$(PY) -m bench.run_bench --limit 5 --examples 1

RESULTS ?= bench_results.json
LANG_CSV ?= data/check.csv

lang-audit:         ## смешение языков по словам: калибровка на эталонах + RESULTS (bench_results.json) против LANG_CSV
	$(PY) -m bench.lang_audit --calibrate --fix-kk $(wildcard $(RESULTS)) --csv $(LANG_CSV) --csv data/synth/holdout_topics.csv

numbers:            ## проверить, что цифры в README и docs совпадают с docs/numbers.json
	$(PY) scripts/project_numbers.py --check

URL ?= http://localhost:8000

preflight:          ## перед показом: /health, /tutor ru и kk, /class/check, web/ без внешних ссылок (URL=...)
	$(PY) scripts/preflight.py --url $(URL)

check-image:        ## перед сдачей: сборка с нуля, лимиты, evalnet, /health, полный бенч и скорость (LIMIT=10 для отладки)
	bash scripts/check_image.sh

MODEL ?= models/model.gguf
ARGS ?=

bench-all:          ## все замеры модели одним запуском -> reports/bench_all/<дата> (MODEL=..., ARGS="--quick --skip-image --skip-judge --dry-run", PREV=...)
	PY=$(PY) bash scripts/bench_all.sh MODEL=$(MODEL) $(ARGS)

REPO ?=
TAG ?=
KAGGLE ?=

release-check:     ## перед отправкой: локальные и публичные пункты, итог ✓/✗/⚠ (REPO=owner/name TAG=v1.1 KAGGLE=user/slug; без них только локальные, OFFLINE=1 — без сети)
	$(PY) scripts/release_check.py $(if $(REPO),--repo $(REPO)) $(if $(TAG),--tag $(TAG)) $(if $(KAGGLE),--kaggle $(KAGGLE)) $(if $(OFFLINE),--offline)

MERGED ?= merged
LLAMA_CPP ?= llama.cpp
LLAMA_BIN_DIR ?= .
GGUF_OUT ?= models

gguf:               ## HF merged -> f16 -> imatrix (data/train.csv) -> Q4_0, IQ4_NL, Q4_K_M, Q8_0 в $(GGUF_OUT)
	$(PY) scripts/build_gguf.py $(MERGED) --out $(GGUF_OUT) --llama-cpp $(LLAMA_CPP) --bin $(LLAMA_BIN_DIR)

verify:             ## без модели и Docker: тесты, цифры, ссылки в docs, бенч rule на 5 записях, секреты, запреты ТЗ
	PY=$(PY) bash scripts/verify.sh

COURSE ?= courses/electricity
COURSE_ARGS ?=

course:             ## учебный пакет -> обновлённый репетитор: эталоны, обучение, кванты, проверка, REPORT.md (COURSE=courses/<имя>, COURSE_ARGS="--url ... --model ...")
	$(PY) scripts/course.py build $(COURSE) --run $(COURSE_ARGS)

course-check:       ## без модели и GPU: валидатор пакета, план сборки и прогон до обучения на заглушке учителя
	$(PY) scripts/course.py validate $(COURSE)
	$(PY) scripts/course.py build $(COURSE) --run --teacher stub --stop-before train --fresh

WORK ?= build
FINAL_ARGS ?=

final-recipe:       ## финальная сборка: merge (train.csv + синтетика) -> LoRA -> GGUF (LLAMA_CPP=..., LLAMA_BIN_DIR=...; WORK=build; FINAL_ARGS="--require-synth"); тот же скрипт запускает Kaggle-ноутбук
	$(PY) scripts/final_recipe.py all --work $(WORK) --llama-cpp $(LLAMA_CPP) --bin $(LLAMA_BIN_DIR) $(FINAL_ARGS)

trim-vocab:         ## срез словаря GGUF до нужных токенов (MODEL=in.gguf OUT=out.gguf; GGUF_PY=путь/к/llama.cpp/gguf-py, если нет пакета gguf); см. docs/VOCAB.md
	$(PY) scripts/trim_vocab.py --model $(MODEL) --out $(OUT) $(if $(GGUF_PY),--gguf-py $(GGUF_PY))

OURS ?= $(MODEL)
OTHER ?=

compare:            ## сравнить модели на своей машине в одинаковых условиях: OURS=наш.gguf OTHER="имя=путь.gguf имя2=образ:тег" [LLAMA_SERVER=...] [ARGS=--limit 20]
	$(PY) scripts/compare.py --ours $(OURS) $(foreach o,$(OTHER),--other $(o)) $(if $(LLAMA_SERVER),--llama-server $(LLAMA_SERVER)) $(ARGS)

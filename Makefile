IMAGE ?= ai-tutor:dev
PY ?= python3

.PHONY: numbers install bench speed serve docker-build docker-run docker-bench check

install:            ## зависимости сервиса
	$(PY) -m pip install -r requirements.txt

bench:              ## метрики и отчёт BENCH_REPORT.md на data/check.csv (бэкенд из TUTOR_BACKEND, по умолчанию rule)
	$(PY) -m bench.run_bench --csv data/check.csv --examples 3

speed:              ## скорость в ток/с (как официальная метрика) против запущенного сервиса и llama-server
	$(PY) -m bench.speed --url http://localhost:8000 --llama-url http://127.0.0.1:8081

serve:              ## сервис локально на :8000
	$(PY) -m uvicorn app.server:app --host 0.0.0.0 --port 8000

docker-build:       ## собрать образ решения (нужен models/model.gguf)
	docker build -t $(IMAGE) .

docker-run:         ## запустить образ в лимитах ТЗ: 8 ГБ RAM, 4 CPU
	docker run --rm -p 8000:8000 --cpus=4 --memory=8g --memory-swap=8g $(IMAGE)

docker-bench:       ## прогнать бенч против запущенного образа
	$(PY) -m bench.run_bench --url http://localhost:8000 --csv data/check.csv

check:              ## быстрая проверка, что всё на месте
	$(PY) -m bench.run_bench --limit 5 --examples 1

numbers:            ## проверить, что цифры в README и docs совпадают с docs/numbers.json
	$(PY) scripts/project_numbers.py --check

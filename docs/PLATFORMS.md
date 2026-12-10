# Платформы

Базовый образ `ghcr.io/pavlentiyys/ai-hackathon-base:latest` собран для `linux/amd64` и `linux/arm64`
(`docker buildx imagetools inspect` показывает оба манифеста): Docker сам берёт нужный.
Поэтому `Dockerfile` и цели `make docker-build`, `make docker-run` платформу не задают, эмуляция не нужна.
Образ решения не привязан к архитектуре: в нём нет скачанных под одну архитектуру бинарников и
сборки llama.cpp с `-march=native`, только `COPY` файлов решения поверх базового образа.
Явный выбор платформы, если нужен: `make docker-build PLATFORM=linux/arm64` (и `docker-run` с той же переменной).

На x86-64 в базовом образе llama.cpp `b13075` выбирает CPU-бэкенд при запуске
(`libggml-cpu-haswell.so`, `-alderlake`, `-zen4`, `-skylakex`, `-sse42`, `-x64` и др.): одна сборка
подходит и для процессоров с AVX-512, и без него. Для arm64 берётся сборка `ubuntu-arm64` того же релиза.

## Потоки

`LLAMA_THREADS` по умолчанию — 4, но не больше доступных ядер: учитываются и `--cpuset-cpus`
(`nproc`), и квота `--cpus` (`/sys/fs/cgroup/cpu.max`, `nproc` её не видит). Замер в контейнере
на этой машине (16 логических ядер):

| Ограничения `docker run` | `nproc` | `cpu.max` | `-t` |
| --- | --- | --- | --- |
| нет | 16 | `max 100000` | 4 |
| `--cpus=4 --cpuset-cpus=0-3` (официальный запуск) | 4 | `400000 100000` | 4 |
| `--cpus=2` | 16 | `200000 100000` | 2 |
| `--cpuset-cpus=0-1` (как машина с 2 ядрами) | 2 | `max 100000` | 2 |
| `--cpus=1.5` | 16 | `150000 100000` | 2 |
| `--cpus=1` | 16 | `100000 100000` | 1 |

Явно заданный `LLAMA_THREADS` всегда главнее. Тест — `tests/test_platforms.py`.

На машине меньше чем с 4 ядрами `make docker-run` не запустится из-за `--cpuset-cpus=0-3`:
уберите этот флаг или укажите существующие ядра (например `--cpuset-cpus=0-1`).

## Что проверено

| Платформа | Способ | Статус |
| --- | --- | --- |
| Linux amd64 (Docker Desktop на Windows 11, WSL2) | `docker build`, `docker run` с официальными лимитами | проверено: `/health` отвечает, `-t 4`; с `--cpus=2 --cpuset-cpus=0-1` — `-t 2` |
| Windows 11 x64, без Docker | `scripts/run_native.ps1` (PowerShell 5.1) | проверено: `/health`, `POST /tutor` на ru и kk — корректный JSON; Ctrl+C гасит llama-server и сервис |
| Windows 11 x64, Git Bash, без Docker | `scripts/run_native.sh` | проверено: `/health`, `POST /tutor` ru и kk, SIGINT и SIGTERM гасят оба процесса |
| Ryzen 5 4600 (AVX2, без AVX-512), Docker | | не проверено (ожидается бэкенд `haswell`) |
| Intel Core i5 13-го поколения, Docker | | не проверено (ожидается бэкенд `alderlake`) |
| macOS Apple Silicon (M4), Docker | нативный arm64-вариант базового образа | не проверено: на нашей машине нет arm64; по манифесту базового образа arm64 есть |
| macOS Apple Silicon, без Docker | `scripts/run_native.sh` + `llama-server` для macOS | не проверено |
| Linux arm64, Docker | нативный arm64-вариант базового образа | не проверено: на нашей машине нет arm64; по манифесту базового образа arm64 есть |
| Linux arm64 / amd64, без Docker | `scripts/run_native.sh` | не проверено на Linux (сам скрипт проверен в Git Bash) |

## Запуск без Docker

Нужны `llama-server` из llama.cpp (в `PATH` или путь в `LLAMA_SERVER`), Python 3.9+ с
`pip install -r requirements.txt` и модель в `models/model.gguf`.

```bash
make run-native                                   # или: bash scripts/run_native.sh
LLAMA_SERVER=/path/to/llama-server bash scripts/run_native.sh
```

```powershell
$env:LLAMA_SERVER = "C:\llama\llama-server.exe"
powershell -ExecutionPolicy Bypass -File scripts\run_native.ps1
```

Скрипты берут флаги `llama-server` из `scripts/llama_server_args.sh` (как в образе), ждут
`/health` (`LLAMA_WAIT`, по умолчанию 60 с), запускают сервис на `http://localhost:8000`
(`PORT`, `HOST` — по умолчанию `127.0.0.1`; `HOST=0.0.0.0` откроет его для других устройств в сети).
Ctrl+C останавливает оба процесса; если один из них упал, второй тоже гасится и скрипт выходит с кодом 1.

## Сравнение на своей машине

Любой желающий может сравнить нашу модель с другими GGUF-моделями или образами на своём компьютере (Windows, macOS, Linux), в одинаковых условиях.
Нужны Python 3.9+ с `pip install -r requirements.txt`, `llama-server` из llama.cpp (в `PATH`, в `LLAMA_SERVER` или
`--llama-server`) и файлы моделей. Скрипт ничего не скачивает и не требует bash.

```bash
python scripts/compare.py --ours models/model.gguf     --other base=/путь/к/base.gguf --other alt=registry.example/tutor:latest
make compare OURS=models/model.gguf OTHER="base=/путь/к/base.gguf" ARGS="--limit 20"   # то же через make
```

Что одинаково для всех моделей: записи `data/check.csv` (`--csv`, `--limit`), флаги `llama-server` как в образе
(`-t 4 -c 2048 -np 1 --cache-ram 256`), температура 0, сервис `app.server` с `FEWSHOT_K=0`, один запрос за другим,
модели запускаются по очереди, перед каждой печатается загрузка CPU (чужая нагрузка искажает результат; для
чистого сравнения закройте тяжёлые программы). Docker-образ для сравнения (`имя=образ:тег`) запускается с лимитами
оценки `--cpus=4 --memory=8g`. GGUF-файл мерится через наш сервис, образ — как он есть, со своим сервисом.

Таблица: JSON %, утечки %, язык %, время ответа (среднее и p95), токены в секунду (медиана), размер файла.
Скорость — как в ТЗ: токены ответа одним токенизатором (GGUF нашей модели через `llama-server /tokenize`,
запасной вариант — transformers Qwen3.5), делённые на время ответа, медиана по записям, прошедшим проверки.
Без токенизатора в столбце прочерк. Сохранить таблицу: `--out reports/compare.md` (рядом `.json`).
Все модели меряются на вашем железе в одинаковых условиях; чужие опубликованные цифры скрипт не использует.
Логика таблицы покрыта тестом `tests/test_compare.py` (на подставных результатах); полный прогон с моделями
на macOS и Linux не проверен, только чтением кода.

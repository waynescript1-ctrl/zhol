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
| Intel Core i5-13400F (13-е поколение, Alderlake), Docker, 10.12.2026 | `docker build -t zhol:plat .`; `docker run -d --cpus=4 --memory=8g --network none zhol:plat` (без сети: запросы через `docker exec ... curl 127.0.0.1:8000`) | проверено: `/health` отвечает через 2,4 с после `docker run` (лимит 60 с); загружен `libggml-cpu-alderlake.so`; `POST /tutor` на ru и kk — HTTP 200, корректный JSON (`diagnosis`, `hint_steps`, `check_question`), заголовка `X-Tutor-Fallback` нет; ответ 1-2 с |
| Ryzen 5 4600 (Zen 2: AVX2, FMA, F16C, BMI2; без AVX-512 и AVX-VNNI), Docker | набор инструкций воспроизведён на i5: во временном контейнере все `libggml-cpu-*.so`, кроме `haswell`, перенесены в `/tmp/off` (`--entrypoint sh`, затем `/entrypoint.sh`), в `/proc/<pid>/maps` llama-server виден только `libggml-cpu-haswell.so`; на самом Ryzen не запускалось | проверено на i5 по набору инструкций: `/health` через 2,5 с, ru и kk — HTTP 200, корректный JSON, без `X-Tutor-Fallback`; время `/tutor` 1,0-2,1 с, как с `alderlake` (1,0-2,0 с) в тех же условиях. Скорость на самом Ryzen это не показывает: частота, кэш и память другие. Переменной окружения для выбора бэкенда ggml в b13075 в `libggml-base.so` не найдено (искали строки `GGML_*`), поэтому бэкенд скрывали удалением файлов |
| Образ `linux/arm64` под эмуляцией (QEMU) | `docker buildx build --platform linux/arm64 --load -t zhol:arm64 .`; `docker run --platform linux/arm64 --cpus=4 --memory=8g --network none -e LLAMA_WAIT=900 -e LLAMA_WARMUP_TIMEOUT=300 -e LLAMA_TIMEOUT=600 -e TUTOR_TIME_BUDGET=600 zhol:arm64`, под эмуляцией QEMU на x86-машине (10.12.2026) | образ arm64 собирается (1,19 ГБ, `aarch64`), llama-server `b13075` для aarch64 стартует и грузит `libggml-cpu-armv9.2_2.so` (под QEMU), `/health` ответил через 62 с (с лимитами по умолчанию llama-server не успевал: прогрев занял 41 с). `POST /tutor` на ru и kk — HTTP 200 и корректный JSON; с лимитами по умолчанию (`LLAMA_TIMEOUT=25`, `TUTOR_TIME_BUDGET=20`) эмуляция не укладывается и сервис отдаёт запасной ответ с `X-Tutor-Fallback`, с увеличенными таймаутами заголовка нет. Время одного `/tutor` под эмуляцией 110-226 с; к скорости на M4 оно не относится, на M4 без эмуляции образ не запускался |
| macOS Apple Silicon, без Docker | `scripts/run_native.sh` + `llama-server` из Homebrew (build 12977) только на CPU (`-ngl 0`) | проверено 10.12 с моделью v1.1 (v1.2 на macOS не перепроверялась): отвечает на страницах демо, тренажёра и кабинета; скорость не замерялась |
| Linux arm64, Docker | нативный arm64-вариант базового образа | проверено 10.12 на Mac с Apple Silicon в colima (Linux arm64, 4 CPU): сборка, запуск без сети, `/health`, ответ модели; скорость не замерялась |
| Linux arm64 / amd64, без Docker | `scripts/run_native.sh` | не проверено на Linux (сам скрипт проверен в Git Bash) |

### Память на длинном прогоне

10.12.2026, i5-13400F, `--cpus=4 --memory=8g --network none`, образ `zhol:plat`, первые 100 записей `data/check.csv`
по одной подряд (скрипт внутри контейнера по `127.0.0.1:8000`), `docker stats --no-stream`, MEM USAGE:

| Запись | умолчания (`--cache-ram 256`) | `LLAMA_EXTRA="--ctx-checkpoints 0"` |
| --- | --- | --- |
| до прогона (после прогрева) | 445 МиБ | 406 МиБ |
| после 25 | 718 МиБ | 675 МиБ |
| после 50 | 731 МиБ | 743 МиБ |
| после 100 | 741 МиБ | 743 МиБ |
| среднее время ответа, с (записи 1-25 / 26-50 / 51-100) | 2,4 / 2,5 / 2,9 | 3,3 / 3,2 / 3,6 |

Рост за 100 записей: 296 МиБ с умолчаниями (меньше 300 МиБ), но почти весь он в первых 25 записях
(+273 МиБ: подгрузка страниц модели и буферы); с 26-й по 100-ю запись только +23 МиБ, то есть линейного роста
по ~40 МБ на запрос нет. Флаг `--ctx-checkpoints N` в b13075 есть; с `0` память та же (743 МиБ), так что он не нужен.
Среднее время во втором прогоне выше; повторных замеров, чтобы отделить разницу от фоновой нагрузки машины,
не делали. Во всех прогонах 100/100 ответов с корректным JSON; запасной ответ (`X-Tutor-Fallback`) был у одной записи из первых
25 в каждом прогоне. Предел `--memory=8g` далеко.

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
(`-t 4 -c 2048 -np 1 --cache-ram 256`), температура 0, сервис `app.server` с `FEWSHOT_K=0` (чистое сравнение моделей, без эталонов и образцов), один запрос за другим,
модели запускаются по очереди, перед каждой печатается загрузка CPU (чужая нагрузка искажает результат; для
чистого сравнения закройте тяжёлые программы). Docker-образ для сравнения (`имя=образ:тег`) запускается с лимитами
из ТЗ `--cpus=4 --memory=8g`. GGUF-файл мерится через наш сервис, образ — как он есть, со своим сервисом.

Таблица: JSON %, утечки %, язык %, время ответа (среднее и p95), токены в секунду (медиана), размер файла.
Скорость — как в ТЗ: токены ответа одним токенизатором (GGUF нашей модели через `llama-server /tokenize`,
запасной вариант — transformers Qwen3.5), делённые на время ответа, медиана по записям, прошедшим проверки.
Без токенизатора в столбце прочерк. Сохранить таблицу: `--out reports/compare.md` (рядом `.json`).
Все модели меряются на вашем железе в одинаковых условиях; чужие опубликованные цифры скрипт не использует.
Логика таблицы покрыта тестом `tests/test_compare.py` (на подставных результатах); полный прогон с моделями
на macOS и Linux не запускался.

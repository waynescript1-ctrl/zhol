# Платформы

Базовый образ `ghcr.io/pavlentiyys/ai-hackathon-base:latest` собран только для `linux/amd64`
(`docker buildx imagetools inspect` показывает один манифест `linux/amd64` и attestation).
Поэтому `Dockerfile` берёт его с явной платформой (`FROM --platform=${BASE_PLATFORM}`, по умолчанию
`linux/amd64`), а `make docker-build` и `make docker-run` передают `--platform linux/amd64`.
На amd64-машине это ничего не меняет: образ до и после правки — `linux/amd64`, тот же базовый слой,
те же 15 слоёв; отличие одно — в `ENV` больше нет `LLAMA_THREADS=4` (см. ниже).

В базовом образе llama.cpp `b13075` с выбором CPU-бэкенда при запуске
(`libggml-cpu-haswell.so`, `-alderlake`, `-zen4`, `-skylakex`, `-sse42`, `-x64` и др.):
одна сборка подходит и для процессоров с AVX-512, и без него.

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
| macOS Apple Silicon (M4), Docker | amd64 через эмуляцию | не проверено: на нашей машине нет arm64. Сборка и запуск идут без ручных флагов; скорость под эмуляцией будет ниже нативной |
| macOS Apple Silicon, без Docker | `scripts/run_native.sh` + `llama-server` для macOS | не проверено |
| Linux arm64, Docker | amd64 через эмуляцию (нужен `binfmt`/QEMU) | не проверено |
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

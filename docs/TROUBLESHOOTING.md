# Если что-то не работает

Формат: **симптом → причина → что сделать**. Всё ниже сверено с `Dockerfile`, `docker/entrypoint.sh`,
`scripts/run_native.sh`, `scripts/llama_server_args.sh`, `app/tutor.py` и `Makefile`.
Быстрая проверка запущенного сервиса — `make preflight` (или `make preflight URL=http://localhost:8080`).

## Модель

**В Docker: в логе рамка «ВНИМАНИЕ: models/model.gguf нет — запущена базовая модель без дообучения».**
Причина: в `models/` нет `model.gguf`. Сборка при этом не падает (`COPY models/ models/` копирует
папку с `.gitkeep`), а `entrypoint.sh` берёт базовую модель из базового образа (`BASE_MODEL_PATH=/opt/models/base.gguf`).
Сервис работает, но без дообучения.
Что сделать: положить GGUF в `models/model.gguf` (`make gguf` или скачать готовый) и пересобрать: `make docker-build`.

**В Docker: «ОШИБКА запуска: нет модели …: положите GGUF-файл в models/model.gguf».**
Причина: нет ни `models/model.gguf`, ни базовой модели (свой базовый образ без `/opt/models/base.gguf`
или переопределены `MODEL_PATH`/`BASE_MODEL_PATH`).
Что сделать: положить модель в `models/model.gguf` и пересобрать; проверить `docker run --rm --entrypoint sh ai-tutor:dev -c 'ls -lh /srv/tutor/models /opt/models'` (имя образа из `make docker-build`; после `docker build -t team-image .` — `team-image`).

**Без Docker: «ОШИБКА запуска: нет модели …/models/model.gguf».**
Причина: `scripts/run_native.sh` и `run_native.ps1` базовую модель не подставляют.
Что сделать: положить файл в `models/model.gguf` или указать путь: `MODEL_PATH=/путь/model.gguf make run-native`.

**«llama-server завершился с кодом … (повреждённая модель или нехватка памяти?)».**
Причина: файл модели обрезан при скачивании или не хватает памяти контейнеру.
Что сделать: сверить размер файла, перекачать; не снижать `--memory` ниже 8 ГБ (`make docker-run`).

**«llama-server не ответил на … за 60 с».**
Причина: модель грузится дольше `LLAMA_WAIT` (медленный диск, медленный процессор).
Что сделать: `docker run … -e LLAMA_WAIT=180 …` или `LLAMA_WAIT=180 make run-native`.

**В логе «llama-server завершился (код …), перезапуск N/5 за 600 с».**
Причина: `llama-server` упал во время работы; `docker/entrypoint.sh` запускает его снова с теми же флагами, а запрос, попавший на падение, ждёт `/health` и повторяется один раз в пределах `LLAMA_TIMEOUT` (25 с, `app/server.py`). Не чаще `LLAMA_RESTART_MAX` раз за `LLAMA_RESTART_WINDOW` секунд (5 и 600), сверх лимита — запасные ответы, пока окно не освободится.
Что сделать: если перезапуски повторяются — та же проверка памяти и файла модели, что выше.

## Платформа

**Apple Silicon (M1–M4) или ARM-Linux: какой вариант образа берётся.**
Причина: базовый образ собран для `linux/amd64` и `linux/arm64`; `Dockerfile` и `make docker-build`/`docker-run`
платформу не задают, Docker берёт вариант хоста, эмуляция не нужна.
Что сделать: проверить `docker buildx imagetools inspect ghcr.io/pavlentiyys/ai-hackathon-base:latest` (должны быть оба
манифеста) и при необходимости выбрать явно: `make docker-build PLATFORM=linux/arm64`. Старый локальный образ,
собранный раньше под amd64, пересобрать. Без Docker — `make run-native` (см. [PLATFORMS.md](PLATFORMS.md)).

**Docker без доступа к сети при сборке.**
Причина и ответ: сборке сеть нужна только чтобы скачать базовый образ `ghcr.io/pavlentiyys/ai-hackathon-base:latest`.
Остальные шаги — `COPY` и `RUN chmod`, `pip install` в `Dockerfile` нет (зависимости уже в базовом образе).
Что сделать: заранее, пока сеть есть, `docker pull ghcr.io/pavlentiyys/ai-hackathon-base:latest`,
дальше `make docker-build` идёт из кэша. Запуску (`make docker-run`) сеть не нужна вообще.

## Порты

**`make serve` / `run-native`: «address already in use» на 8000.**
Причина: порт занят другим процессом (старый сервис, другой контейнер).
Что сделать: найти и остановить (`lsof -i :8000`, в Windows `netstat -ano | findstr :8000`) или взять другой
порт: `PORT=8080 make run-native`, `python -m uvicorn app.server:app --port 8080`; в Docker — `-p 8080:8000`
вместо `-p 8000:8000`. Проверка: `make preflight URL=http://localhost:8080`.

**Без Docker: занят 8081.**
Причина: 8081 — порт `llama-server` (`LLAMA_SERVER_PORT` в `scripts/llama_server_args.sh`), его держит
прошлый `llama-server`.
Что сделать: остановить старый процесс или `LLAMA_SERVER_PORT=8082 make run-native` (`LLAMA_URL`
скрипт выставит сам). В Docker 8081 живёт внутри контейнера и наружу не публикуется — конфликта нет.

## Условия запуска

**`--read-only`: ошибки записи.**
Причина: сервис сам ничего не пишет на диск (в `app/` нет записи файлов), `llama-server` запускается с
`--log-disable`. Писать можно только в `/tmp` — в `make docker-run` это `--tmpfs /tmp:size=512m`.
Что сделать: если запускаете вручную, добавить `--tmpfs /tmp:size=512m`; свои отладочные файлы класть в `/tmp`.

**`make docker-run` не стартует на машине меньше чем с 4 ядрами.**
Причина: флаг `--cpuset-cpus=0-3` требует ядра 0–3.
Что сделать: запустить командой из `Makefile`, заменив флаг на существующие ядра, например
`--cpus=2 --cpuset-cpus=0-1`.

**Медленно на машине с <4 ядрами, часть ответов — общие («запасные»).**
Причина: потоков `llama-server` = min(4, доступные ядра) (`llama_default_threads`), генерация идёт дольше;
на ответ отведено `TUTOR_TIME_BUDGET=20` с, запрос к модели обрывается по `LLAMA_TIMEOUT=25` с —
после этого отдаётся запасной ответ по формату ТЗ.
Что сделать: сократить длину ответа `-e LLAMA_MAX_TOKENS=200`; не задавать `LLAMA_THREADS` больше числа ядер;
замерить скорость: `make speed`.

## Ответы

**Запись на казахском, а ответ на русском.**
Причины:
1. в запросе нет `language` или он не распознан — тогда язык берётся по условию: казахский, только если в
   условии или ответе ученика есть буквы `әғқңөұүһі`. Распознаются `kk`, `kz`, `kaz`, `қаз`, `каз` (любой регистр);
2. модель ответила по-русски: сервис повторяет запрос с указанием языка, а поля не на том языке заменяет
   казахскими запасными; русское поле без частых русских слов («Перечитай условие задачи») распознаётся по основам
   русских слов (`looks_russian`, тест `tests/traps/test_trap_language.py::test_kk_row_plain_russian_field`).

Что сделать: передавать `"language": "kk"` явно и проверить:

```bash
curl -s localhost:8000/tutor -H 'Content-Type: application/json' \
  -d '{"language":"kk","subject":"math","task":"9·10 қанша болады?","correct_answer":"90","student_answer":"91"}'
```

**Ответ всегда один и тот же общий текст.**
Причина: запущен `TUTOR_BACKEND=rule` (шаблон без модели, по умолчанию вне Docker) или `llama-server` недоступен.
Что сделать: в Docker бэкенд `llamacpp` задан в образе; без Docker — `make run-native` (выставляет
`TUTOR_BACKEND=llamacpp`); проверить `curl localhost:8081/health`.

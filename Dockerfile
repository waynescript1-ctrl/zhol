# Образ решения команды. Базовый образ организатора уже содержит llama.cpp (CPU),
# Python с зависимостями сервиса и базовую модель Qwen3.5-0.8B (/opt/models/base.gguf).
# Сборка базового образа — base/Dockerfile.
ARG BASE_IMAGE=ghcr.io/pavlentiyys/ai-hackathon-base:latest
# Базовый образ собран для linux/amd64 и linux/arm64: Docker берёт нужный вариант сам.
# Платформу не фиксируем; образ решения не привязан к архитектуре (нет скачанных бинарников и своей сборки llama.cpp).
FROM ${BASE_IMAGE}

WORKDIR /srv/tutor
# fastapi, uvicorn, pydantic, requests уже есть в базовом образе: сборка без сети

COPY app/ app/
COPY scripts/ scripts/
COPY web/ web/
COPY courses/ courses/
COPY prompts/ prompts/
COPY data/train.csv data/train.csv
COPY data/synth/synth_final.csv data/synth/synth_final.csv
COPY models/ models/
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Знакомый тип задачи (тема и тип ошибки однозначно найдены в data/train.csv) — эталонный разбор
# группы с пометкой X-Tutor-Fallback: 1 (app/lookup.py). Иначе отвечает модель: эталон группы идёт ей
# примером; проверочный вопрос темы — из эталона, диагноз и шаги пишет модель.
ENV TUTOR_BACKEND=llamacpp \
    MODEL_PATH=/srv/tutor/models/model.gguf \
    LLAMA_URL=http://127.0.0.1:8081 \
    FEWSHOT_K=1 \
    FEWSHOT_MODE=lookup \
    TUTOR_REF_LOOKUP=1 \
    TUTOR_REF_FIELDS=check

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]

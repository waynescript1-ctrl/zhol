# Образ решения команды. Базовый образ организатора уже содержит llama.cpp (CPU),
# Python с зависимостями сервиса и базовую модель Qwen3.5-0.8B (/opt/models/base.gguf).
# Сборка базового образа — base/Dockerfile.
ARG BASE_IMAGE=ghcr.io/pavlentiyys/ai-hackathon-base:latest
# Базовый образ есть только для linux/amd64. Платформа задана явно, чтобы на Apple Silicon
# и ARM-Linux `docker build` без флагов не искал arm64-вариант (его нет), а собирал amd64
# и запускал через эмуляцию. На amd64-хосте это ничего не меняет.
ARG BASE_PLATFORM=linux/amd64
FROM --platform=${BASE_PLATFORM} ${BASE_IMAGE}

WORKDIR /srv/tutor
# fastapi, uvicorn, pydantic, requests уже есть в базовом образе: сборка без сети

COPY app/ app/
COPY scripts/ scripts/
COPY web/ web/
COPY courses/ courses/
COPY prompts/ prompts/
COPY data/train.csv data/train.csv
COPY models/ models/
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV TUTOR_BACKEND=llamacpp \
    MODEL_PATH=/srv/tutor/models/model.gguf \
    LLAMA_URL=http://127.0.0.1:8081 \
    FEWSHOT_K=0

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]

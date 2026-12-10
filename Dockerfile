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

# Отвечает модель на каждую задачу. Пример в промпте — эталон из data/train.csv той группы (тема, язык,
# вердикт, тип ошибки), которую определило условие (app/lookup.py).
# FEWSHOT_PLACE=inline: эталон своей группы идёт в сообщении задачи — модель повторяет его формулировки
# с числами этой задачи; модель v1.2 обучена на таких сообщениях и сама ставит числа своей задачи.
# FEWSHOT_ADAPT=0: эталон идёт как есть, без заранее подставленных чисел (так модель обучалась). FEWSHOT_GROUP_VOCAB=0.15: группа не принимается, если больше 15 % слов
# условия нет в задачах группы (похожая задача другой темы). FEWSHOT_LOOKUP_FALLBACK=none: группы нет
# (новая тема) — ответ без примера.
ENV TUTOR_BACKEND=llamacpp \
    MODEL_PATH=/srv/tutor/models/model.gguf \
    LLAMA_URL=http://127.0.0.1:8081 \
    FEWSHOT_K=1 \
    FEWSHOT_MODE=lookup \
    FEWSHOT_PLACE=inline \
    FEWSHOT_ADAPT=0 \
    FEWSHOT_GROUP_VOCAB=0.15 \
    FEWSHOT_LOOKUP_FALLBACK=none \
    LLAMA_EXTRA="--spec-type ngram-simple --spec-ngram-simple-size-n 4 --spec-ngram-simple-size-m 16"
# --spec-type ngram-simple: спекулятивное декодирование без второй модели — черновик следующих токенов
# берётся из уже написанного текста (условие, пример в промпте), модель проверяет его за один шаг.
# Текст ответа тот же, ответ быстрее. Флаг есть в llama.cpp b13075 базового образа.

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]

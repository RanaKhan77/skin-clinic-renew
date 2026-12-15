# API image (F-01-T08, PRD req. 11). Runtime libraries only; settings come from the environment at
# run time, never from the image. Migrations are a separate command, never run on start (inv#4):
#   docker compose run --rm api alembic upgrade head
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --home-dir /app --shell /usr/sbin/nologin app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Code stays owned by root and read-only to the API process; only the file storage folder
# (a named volume in compose) is writable by it.
COPY . .
RUN mkdir -p var/files && chown -R app:app var

USER app
EXPOSE 8030
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8030"]

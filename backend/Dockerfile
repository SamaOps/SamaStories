FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libraqm0 curl && rm -rf /var/lib/apt/lists/*
# Kalam: the handwriting face for postcards and film words (covers Latin and Devanagari). SIL Open Font License.
RUN mkdir -p /srv/fonts && curl -fsSL -o /srv/fonts/Kalam-Regular.ttf https://raw.githubusercontent.com/google/fonts/main/ofl/kalam/Kalam-Regular.ttf
WORKDIR /srv/app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/alembic.ini ./alembic.ini
COPY backend/migrations ./migrations
COPY web /srv/web
ENV FONT_PATH=/srv/fonts/Kalam-Regular.ttf WEB_DIR=/srv/web PYTHONUNBUFFERED=1
RUN useradd -m sama
USER sama
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--workers", "2"]

# Public website for AgriAgent Punjab: builds the web app, then serves API + site on port 8000.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-dashboard.txt ./
RUN pip install --no-cache-dir -r requirements-dashboard.txt
COPY . .
COPY --from=web /web/dist ./web/dist
ENV PYTHONUNBUFFERED=1
ENV AGRI_UPLOAD_DIR=/data/uploads
VOLUME /data/uploads
EXPOSE 8000
# Hosts such as Render, Heroku and Cloud Run pass the port in $PORT; 8000 locally.
CMD ["sh", "-c", "python dashboard.py --host 0.0.0.0 --port ${PORT:-8000}"]

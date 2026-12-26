FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim AS backend

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend-builder /app/frontend/dist ./static

# Overwrite config.json for container deployment (same-origin, no CORS)
ARG API_BASE_URL=/
RUN echo '{"API_BASE_URL":"'"${API_BASE_URL}"'","APP_TITLE":"Agent Control System"}' \
    > static/config.json

RUN mkdir -p logs

# OpenShift runs containers as an arbitrary UID that belongs to group 0 (root).
# Make /app group-writable so the process can write logs/ without a fixed UID.
RUN chgrp -R 0 /app && chmod -R g=u /app

EXPOSE 8001 50051

# --proxy-headers: honour X-Forwarded-Proto from the platform's TLS terminator,
# otherwise scheme-relative URLs (e.g. slash redirects) come out as http://
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001", "--proxy-headers", "--forwarded-allow-ips=*"]

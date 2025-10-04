# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

FROM python:3.12-slim

LABEL org.opencontainers.image.title="cloudreve-mcp" \
      org.opencontainers.image.description="MCP adapter for Cloudreve" \
      org.opencontainers.image.url="https://github.com/lovecatchuan/cloudreve_mcp" \
      org.opencontainers.image.source="https://github.com/lovecatchuan/cloudreve_mcp" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.authors="Love Cat"


ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

COPY . /app

RUN mkdir -p /data/download

EXPOSE 5001

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=5 \
    CMD curl -fsS http://localhost:5001/health | grep -q '"status"' || exit 1

CMD ["python", "server.py"]

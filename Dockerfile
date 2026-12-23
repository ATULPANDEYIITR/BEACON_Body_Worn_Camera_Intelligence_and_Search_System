FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BEACON_HOST=0.0.0.0 \
    BEACON_PORT=8080 \
    BEACON_DATABASE=/var/lib/beacon/beacon.sqlite3 \
    BEACON_MEDIA_DIR=/var/lib/beacon/media

RUN groupadd --system --gid 10001 beacon \
    && useradd --system --uid 10001 --gid beacon --home-dir /nonexistent --shell /usr/sbin/nologin beacon \
    && mkdir -p /app /var/lib/beacon/media \
    && chown -R beacon:beacon /app /var/lib/beacon

WORKDIR /app
COPY --chown=beacon:beacon beacon ./beacon
COPY --chown=beacon:beacon main.py ./main.py

USER beacon:beacon
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8080/healthz', timeout=2)"

ENTRYPOINT ["python", "-m", "beacon"]

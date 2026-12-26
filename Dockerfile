FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng fonts-noto-core \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 altron && useradd --uid 10001 --gid 10001 --create-home altron
COPY web/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY --chown=10001:10001 web/altron_web /app/altron_web
RUN mkdir -p /var/lib/altron && chown -R 10001:10001 /var/lib/altron
USER 10001:10001
ENV ALTRON_DATA_DIR=/var/lib/altron ALTRON_SECURE_COOKIES=1
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 CMD python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8765/readyz',timeout=3).status==200" || exit 1
CMD ["sh", "-c", "python -m altron_web.preflight --strict && exec uvicorn altron_web.app:app --host 0.0.0.0 --port 8765 --workers 1"]

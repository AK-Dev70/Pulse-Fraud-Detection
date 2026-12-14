FROM python:3.12-slim-bookworm
WORKDIR /opt/pulse
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 pulse && mkdir runs && chown pulse runs
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY pulse/ pulse/
COPY artifacts/ artifacts/
COPY tests/kafka_smoke.py /opt/pulse/kafka_smoke.py
USER pulse
EXPOSE 8766
HEALTHCHECK --interval=8s --timeout=4s --start-period=25s --retries=5 CMD ["python","-c","import urllib.request;urllib.request.urlopen('http://127.0.0.1:8766/health', timeout=3)"]
CMD ["python","-m","uvicorn","pulse.api:app","--host","0.0.0.0","--port","8766","--no-access-log"]

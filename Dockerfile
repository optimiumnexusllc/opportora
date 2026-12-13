# syntax=docker/dockerfile:1.7
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ANONYMIZED_TELEMETRY=false BROWSER_USE_AUTO_LOGIN=false
WORKDIR /srv

# Chromium pour l'agent Browser-Use (désactivable : --build-arg WITH_AGENTS=0)
ARG WITH_AGENTS=1
RUN if [ "$WITH_AGENTS" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends chromium fonts-liberation fonts-noto-core \
      && rm -rf /var/lib/apt/lists/* ; fi

# Reconnaissance de texte (OCR) des dossiers d'appel d'offres scannés : français, anglais, portugais, arabe
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng \
      tesseract-ocr-por tesseract-ocr-ara && rm -rf /var/lib/apt/lists/*

# Versions verrouillées, empreintes SHA-256 vérifiées : l'image contient exactement ce que la CI a testé
COPY requirements.lock requirements-agents.lock ./
RUN if [ "$WITH_AGENTS" = "1" ]; then pip install --require-hashes -r requirements-agents.lock; \
    else pip install --require-hashes -r requirements.lock; fi

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
ARG GIT_SHA=dev
ENV OPP_RELEASE=$GIT_SHA

RUN useradd -m -u 10001 opportora && chown -R opportora /srv
USER opportora
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=4).status==200 else 1)"
CMD ["gunicorn", "app.main:app", "-k", "uvicorn.workers.UvicornWorker", "-w", "3", "-b", "0.0.0.0:8000", \
     "--forwarded-allow-ips", "*", "--timeout", "60", "--access-logfile", "-"]

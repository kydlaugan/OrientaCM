FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=scoguide_project.settings \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    FLASK_HOST=0.0.0.0 \
    FLASK_PORT=5000 \
    DJANGO_DEBUG=false

WORKDIR /app

# Outils système minimaux (curl pour le HEALTHCHECK, certificats TLS)
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Installation des dépendances Python (couche mise en cache séparément du code)
COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copie du projet Django ScoGuide et de la base de connaissances structurée
COPY manage.py config.py docker-entrypoint.sh ./
COPY scoguide_project/ ./scoguide_project/
COPY scoguide/ ./scoguide/
COPY services/ ./services/
COPY scripts/ ./scripts/
COPY rag_data/ ./rag_data/

# Utilisateur non-root + droits sur les répertoires persistants
RUN chmod +x /app/docker-entrypoint.sh \
    && mkdir -p /app/chroma_ipes_db /app/.cache/fastembed /app/data /app/staticfiles \
    && useradd -m -u 1000 appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 \
  CMD curl -fsS http://127.0.0.1:5000/api/health || exit 1

ENTRYPOINT ["/app/docker-entrypoint.sh"]

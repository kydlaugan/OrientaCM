#!/usr/bin/env bash
set -euo pipefail

export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-scoguide_project.settings}"

# 1. Application automatique des migrations Django (création/mise à jour du schéma DB)
echo "[entrypoint] Application des migrations Django..."
python manage.py migrate --noinput

# 2. Collecte des fichiers statiques en mode production (WhiteNoise)
if [[ ! "${LIVE_RELOAD:-false}" =~ ^(1|true|TRUE|yes|YES)$ ]]; then
  echo "[entrypoint] Collecte des fichiers statiques (collectstatic)..."
  python manage.py collectstatic --noinput --clear >/dev/null 2>&1 || true
fi

# 3. Vérification et indexation automatique de la base vectorielle ChromaDB au démarrage
if [[ "${USE_CHROMADB:-false}" =~ ^(1|true|TRUE|yes|YES)$ ]]; then
  CHROMA_DIR="${CHROMA_PERSIST_DIR:-/app/chroma_ipes_db}"
  NEEDS_INDEX=$(python - <<'PY'
import os
from config import Config

if os.getenv("FORCE_REINDEX", "").strip().lower() in ("1", "true", "yes"):
    print("yes:force")
    raise SystemExit(0)

expected = sum(1 for line in Config.CHUNKS_PATH.open("r", encoding="utf-8") if line.strip())
try:
    import chromadb
    client = chromadb.PersistentClient(path=Config.CHROMA_PERSIST_DIR)
    col = client.get_collection(name=Config.CHROMA_COLLECTION)
    count = col.count()
    if count >= expected:
        print(f"no:{count}/{expected}")
    else:
        print(f"yes:incomplete({count}/{expected})")
except Exception as exc:
    print(f"yes:missing({exc.__class__.__name__})")
PY
)
  if [[ "${NEEDS_INDEX}" == yes:* ]]; then
    echo "[entrypoint] Indexation ChromaDB requise (${NEEDS_INDEX#yes:}) dans ${CHROMA_DIR}..."
    python scripts/build_vector_index.py
  else
    echo "[entrypoint] Base vectorielle ChromaDB prête (${NEEDS_INDEX#no:} vecteurs) dans ${CHROMA_DIR}."
  fi
fi

GUNICORN_ARGS=(
  -w 1
  --threads 4
  -b "0.0.0.0:${FLASK_PORT:-5000}"
  --timeout 120
  --error-logfile -
)

if [[ "${GUNICORN_RELOAD:-false}" =~ ^(1|true|TRUE|yes|YES)$ ]]; then
  GUNICORN_ARGS+=(--reload --reload-engine=poll)
fi

if [[ ! "${LIVE_RELOAD:-false}" =~ ^(1|true|TRUE|yes|YES)$ ]]; then
  GUNICORN_ARGS+=(--access-logfile -)
fi

echo "[entrypoint] Démarrage de ScoGuide Django (Gunicorn 1 worker / 4 threads sur 0.0.0.0:${FLASK_PORT:-5000}, reload=${GUNICORN_RELOAD:-false}, live_reload=${LIVE_RELOAD:-false})..."
exec gunicorn "${GUNICORN_ARGS[@]}" "scoguide_project.wsgi:application"

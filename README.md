# OrientaCM — Agent RAG Flask d'Orientation sur les IPES du Cameroun

Application web **Flask** dotée d'un **agent RAG hybride avec Tool-Calling** conçu pour aider les élèves camerounais sortant de Terminale (Baccalauréat / GCE A-Level) à s'orienter parmi les **413 IPES autorisés** du **Répertoire officiel MINESUP 2022**.

---

## Architecture du projet

```text
.
├── app.py                              # Application Flask (routes Web + API REST)
├── requirements.txt                    # Dépendances Python
├── .env.example                        # Modèle de configuration (Gemini / OpenAI / Ollama / ChromaDB)
├── rag/
│   ├── config.py                       # Configuration centralisée (.env)
│   ├── retriever.py                    # Moteur RAG Hybride (BM25+ avec synonymes + ChromaDB RRF optionnel)
│   ├── tools.py                        # 5 outils déterministes + hybrides appelés par le LLM
│   └── agent.py                        # Agent conversationnel (Gemini, OpenAI/Ollama, et mode Démo hors-ligne)
├── scripts/
│   └── build_vector_index.py           # Indexation optionnelle dans ChromaDB (embeddings locaux, Gemini ou OpenAI)
├── templates/
│   └── index.html                      # Interface de chat moderne avec filtres et modale de fiche IPES
├── static/
│   ├── style.css                       # Styles responsive
│   └── app.js                          # Client chat + rendu Markdown + affichage des sources MINESUP
├── tests/
│   └── test_rag_engine.py              # Tests automatisés du moteur RAG et des outils
└── rag_data/                           # Base de connaissances extraite du PDF MINESUP
    ├── rag_chunks.jsonl                # 1 711 chunks prêts pour le RAG
    ├── ipes_structured.json            # 413 IPES structurés
    ├── cadre_reglementaire_et_stats.json
    ├── indexes/                        # Index inversés (régions/villes, diplômes, domaines, spécialités)
    └── knowledge_base_md/              # 12 fichiers Markdown prêts à l'emploi
```

---

## Démarrage rapide

### 1. Créer un environnement virtuel et installer les dépendances

Avec `uv` (recommandé) ou `pip` :

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configurer le fournisseur LLM (`.env`)

```bash
cp .env.example .env
```

Modifiez `.env` selon le LLM souhaité :
- **Google Gemini** (`LLM_PROVIDER=gemini`) : renseignez `GEMINI_API_KEY` (modèle par défaut : `gemini-3.5-flash-lite`).
- **OpenAI / Groq / OpenRouter / Ollama** (`LLM_PROVIDER=openai` ou `ollama`) : renseignez `OPENAI_API_KEY`, `OPENAI_MODEL` et éventuellement `OPENAI_BASE_URL`.
- **Sans clé API (Mode Démo immédiat)** : si aucune clé n'est renseignée, l'application démarre automatiquement en mode `offline` et renvoie directement les résultats structurés du moteur RAG hybride.

### 3. Activer la base vectorielle locale ChromaDB (recherche sémantique)

OrientaCM combine **recherche sémantique vectorielle locale (ChromaDB + FastEmbed ONNX multilingue)** et **BM25+** par fusion **RRF** :

```bash
python scripts/build_vector_index.py
# Puis dans .env : USE_CHROMADB=true
```

### 4. Lancer avec Docker Compose (recommandé)

```bash
# Construire et démarrer le conteneur (indexe automatiquement ChromaDB au 1er démarrage)
docker compose up -d --build

# Suivre les logs
docker compose logs -f orientacm

# Arrêter
docker compose down
```

### 5. Ou lancer localement sans Docker

```bash
python app.py
```

Ouvrez ensuite : **http://127.0.0.1:5000**

Pour la production hors Docker (Gunicorn, 1 worker multi-threadé pour conserver les sessions en mémoire) :
```bash
gunicorn -w 1 --threads 4 -b 0.0.0.0:5000 --timeout 120 "app:create_app()"
```

---

## Endpoints API REST

| Méthode | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Interface web conversationnelle (chat + filtres + fiches IPES cliquables) |
| `POST` | `/api/chat` | Dialogue RAG (`{"message": "...", "session_id": "...", "filters": {"ville": "Douala"}}`) |
| `POST` | `/api/chat/reset` | Réinitialise l'historique d'une session |
| `GET` | `/api/search` | Recherche directe (`?q=genie+logiciel&ville=Douala&diplome=BTS`) |
| `GET` | `/api/ipes/<ipes_id>` | Fiche JSON complète d'un IPES (ex: `/api/ipes/IPES-LIT-081`) |
| `GET` | `/api/metadata` | Régions, villes, diplômes, domaines et statistiques |
| `GET` | `/api/health` | État du serveur, du fournisseur LLM et du moteur RAG |

---

## Lancer les tests

```bash
# Suite complète (moteur RAG, agent mocké, sessions, API Flask) — sans appel réseau
.venv/bin/python -m unittest discover -s tests -p "test_*.py" -v

# Tests d'intégration réels avec votre clé API Gemini
RUN_LIVE_LLM_TESTS=1 .venv/bin/python -m unittest tests/test_live_gemini.py -v
```

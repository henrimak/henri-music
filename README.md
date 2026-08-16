# Manuskript-Werkbank

Lokal betriebene Schreibumgebung für Romane über fünf Auflösungsebenen. Phase 1: Editor, JSON-Persistenz, Register, Import/Export — **ohne KI**.

## Start

```bash
# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export MW_DATA_DIR=../data/projects
uvicorn app.main:app --host 0.0.0.0 --port 8000 --app-dir .

# Frontend (zweites Terminal)
cd frontend
npm install
npm run dev
```

Öffne http://localhost:5173 — API unter http://localhost:8000/api/health.

## Phase 2

Modellprofile unter `data/app/model_profiles.json`. Schlüssel nur serverseitig:

```bash
export ANTHROPIC_API_KEY=...
export OPENAI_API_KEY=...
export LM_STUDIO_BASE_URL=http://<lm-host>:1234/v1
```

In der Assistenzspalte: Kontextvorschau (editierbar), Profilwahl, Text vorschlagen / Kritik, Diff, Übernehmen / Absätze / Verwerfen / Nachschärfen.

## Architektur

Siehe [ARCHITECTURE.md](./ARCHITECTURE.md). Freigegebene Entscheidungen §11: Nicepage-Repo ersetzt, Question.status aus Events, optionales `time_sort`, Wissen positiv-only, DnD nur `sort`, UI Deutsch, keine Auth, Produktname Manuskript-Werkbank.

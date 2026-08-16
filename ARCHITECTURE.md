# Manuskript-Werkbank — Architektur (Phase 0)

**Status:** Freigegeben (2026-08-16) — Phase 1 in Umsetzung  
**Entscheidungen §11:** alle Vorschläge angenommen (Repo ersetzen, status aus Events, `time_sort`, Wissen positiv-only, Arc-Alias, DnD nur sort, UI DE, keine Auth, Name Manuskript-Werkbank)  
**Schema-Version:** `1`  
**Arbeitstitel:** Manuskript-Werkbank  
**Bezug:** Konzept §1–§15 (dieses Dokument operationalisiert sie)

---

## 0. Architekturentscheidungen (kurz begründet)

| Entscheidung | Wahl | Warum |
|---|---|---|
| Wahrheit | Projektordner (JSON + MD) | Git-tauglich, diff-freundlich, extern editierbar |
| Index | SQLite (WAL), jederzeit neu aufbaubar | Suche, Sortierung, Auswertungen; kein Single Source of Truth |
| Schreibreihenfolge | Datei atomar → Index | Crash mitten im Speichern zerstört keinen Index-only-Zustand |
| Kapitel 3/4/5 | Drei `document`-Sichten am selben `chapter` | Keine Sync-Probleme zwischen Baumknoten |
| API | FastAPI REST + SSE | Einfach, LAN-tauglich, Streaming ohne WebSocket-Overhead |
| Frontend | React/Vite/TS + TipTap | Absatzselektion für partielle Vorschlagsübernahme |
| LLM | Nur Server-seitig, erst Phase 2+ | Phase 1 muss allein als Editor tragen |
| IDs | Stabile String-IDs (`proj-…`, `ch-047`, …) | Überleben Reindex und JSON-Roundtrip |

---

## 1. Repository-Schnitt (Zielstruktur)

```
manuskript-werkbank/
├── ARCHITECTURE.md          # dieses Dokument
├── README.md
├── .env.example
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py              # FastAPI app, lifespan (startup reindex check)
│   │   ├── config.py            # pydantic-settings aus .env
│   │   ├── db.py                # engine, session, WAL pragma
│   │   ├── models/              # SQLModel-Tabellen (= Index)
│   │   ├── schemas/             # Pydantic Request/Response DTOs
│   │   ├── api/                 # Router je Domäne
│   │   ├── persistence/         # JSON/MD Wahrheit + atomic write + migrate
│   │   ├── services/            # Domänenlogik (registers, dirty, wordcount…)
│   │   ├── compiler/            # Phase 3: compile_context (Stub-Schnitt hier)
│   │   ├── llm/                 # Phase 2+: Provider, routing, health
│   │   └── export_import/       # MD/DOCX/JSON Vollbackup
│   └── tests/
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   └── src/
│       ├── api/                 # typed fetch client
│       ├── components/
│       │   ├── layout/          # 3-Spalten-Shell
│       │   ├── navigator/
│       │   ├── editor/
│       │   ├── assistant/       # Phase 1: Kontext/Versionen; Phase 2: Diff
│       │   └── registers/       # Fragen, Wissen, Spannungskurve
│       ├── hooks/
│       ├── pages/
│       └── styles/
└── data/                        # Laufzeit: Projekte leben hier (gitignore)
    └── projects/
        └── <slug>/
```

**Phase-1-Module (implementieren):** `models`, `schemas`, `api`, `persistence`, `services` (Register + Dirty-Markierung ohne LLM-Audit), `export_import`, Frontend-CRUD/Editor/Register.  
**Phase-2+-Module (nur Schnittstellen in diesem Dokument):** `llm`, `compiler`, Suggestion-SSE, Audit-Aktion.

---

## 2. Projektordner (Wahrheit)

```
<data>/projects/<slug>/
  meta.json                 # slug, schema_version, paths, mtimes-Index-Hilfe
  projekt.json              # Ebene 1
  struktur.json             # Ebene 2 (arcs)
  fragen.json               # Fragenregister + Events (projektweit)
  kapitel/
    001.json
    001.prosa.md            # optional, wenn prose existiert
    001.lektorat.md         # optional, Ebene 5b
    …
  versionen/
    <document_id>/
      v0001.md              # append-only; Frontmatter: version, author, created
  export/                   # vom Nutzer ausgelöste Exporte
  index.sqlite              # regenerierbar; darf gelöscht werden
  logs/
    llm.jsonl               # Phase 2+; Phase 1 leer/unbenutzt
```

### 2.1 Atomare Schreibregel

1. Inhalt nach `<path>.tmp` schreiben  
2. `flush` + `fsync`  
3. `os.replace(tmp, path)`  
4. Index-Transaktion aktualisieren  
5. Bei Index-Fehler: Datei bleibt Quelle; nächster Start/Reindex heilt

### 2.2 Start / Reindex

Beim App-Start und per `POST /api/projects/{id}/rebuild-index`:

1. Alle JSON/MD im Ordner lesen (schema_version migrieren)  
2. SQLite-Tabellen leeren (projektbezogen) und neu befüllen  
3. `meta.json` / Datei-mtimes mit Index-`updated` abgleichen  

**Abweichungsregel:** Wenn Ordner-mtime neuer als Index-Eintrag → Reindex der betroffenen Datei(en). Wenn Index neuer als Ordner → Ordner ist Wahrheit; Index verliert (kein Zurückschreiben aus SQLite in Dateien außer über explizite App-Writes).

---

## 3. JSON-Schemas (schema_version: 1)

Alle Dateien tragen `"schema_version": 1`. Migrationen: `persistence/migrate.py` mit `migrate(doc, from_v, to_v)`.

### 3.1 `projekt.json`

```json
{
  "schema_version": 1,
  "id": "proj-…",
  "title": "string",
  "premise": "string",
  "genre": "string",
  "audience": "string",
  "logline": "string",
  "themes": ["string"],
  "style_sample": "string",
  "target_wordcount": 90000,
  "pov_default": "char-… | null",
  "tense": "present | past | other",
  "created": "ISO-8601",
  "updated": "ISO-8601",
  "settings": [
    {
      "key": "technische_tiefe",
      "value_int": 7,
      "value_text": null
    }
  ],
  "setting_rubrics": [
    {
      "key": "technische_tiefe",
      "bands": [
        { "min": 0, "max": 2, "directive": "…" },
        { "min": 3, "max": 7, "directive": "…" },
        { "min": 8, "max": 10, "directive": "…" }
      ]
    }
  ],
  "strands": [
    {
      "id": "strand-…",
      "name": "string",
      "color": "#RRGGBB",
      "pov_character_id": "char-… | null",
      "description": "string",
      "sort": 0
    }
  ],
  "characters": [
    {
      "id": "char-…",
      "name": "string",
      "role": "string",
      "age": "string | null",
      "voice": "string",
      "goal": "string",
      "secret": "string",
      "arc": "string",
      "notes": "string"
    }
  ],
  "places": [
    {
      "id": "place-…",
      "name": "string",
      "description": "string"
    }
  ],
  "canon_facts": [
    {
      "id": "canon-…",
      "key": "string",
      "value": "string",
      "unit": "string | null",
      "scope": "string | null",
      "locked": true,
      "source_chapter_id": "ch-… | null"
    }
  ]
}
```

**Default-Regler-Keys (Phase 1 anlegen, UI erweiterbar):**  
`technische_tiefe`, `pace`, `spannung`, `emotionale_bindung`, `erzaehldistanz`, `humor`, `dialoganteil`, `explizitheit`, `satzlaengenvarianz` — jeweils 0–10 mit Seed-Rubriken aus Konzept §5.

### 3.2 `struktur.json`

```json
{
  "schema_version": 1,
  "project_id": "proj-…",
  "arcs": [
    {
      "id": "arc-…",
      "strand_id": "strand-… | null",
      "level": 2,
      "title": "string",
      "body": "markdown",
      "sort": 0,
      "status": "draft | active | done",
      "document": {
        "version": 1,
        "content": "markdown",
        "dirty": false,
        "updated": "ISO-8601"
      }
    }
  ]
}
```

> Arc-Body und versioniertes Dokument sind bewusst redundant nur als Komfort: **kanonisch** ist `document.content` / Versionen unter `versionen/`. `body` ist Alias des aktuellen Stands und wird beim Schreiben synchron gehalten (Vermeidung doppelter Editierpfade in der UI).

### 3.3 `fragen.json`

```json
{
  "schema_version": 1,
  "project_id": "proj-…",
  "questions": [
    {
      "id": "q-…",
      "label": "string",
      "type": "Raetsel | Bedrohung | Versprechen | Beziehung | Ziel",
      "strand_id": "strand-… | null",
      "importance": 1,
      "status": "offen | teilweise | beantwortet | fallengelassen",
      "opened_chapter_id": "ch-… | null",
      "closed_chapter_id": "ch-… | null",
      "planned_close_arc_id": "arc-… | null",
      "notes": "string",
      "events": [
        {
          "id": "qe-…",
          "chapter_id": "ch-…",
          "kind": "gestellt | verschaerft | teilbeantwortet | falsche_Fahrte | beantwortet | fallengelassen",
          "note": "string",
          "sort": 0
        }
      ]
    }
  ]
}
```

**Berechnet, nie persistiert:** „offen bei Kapitel N“ = letzte Event-Art vor/gleich N ∈ {gestellt, verschärft, teilbeantwortet, falsche_Fährte} und nicht beantwortet/fallengelassen; Status-Feld am Question ist **aggregierter Projektstatus** (manuell oder aus Events abgeleitet beim Speichern eines Events — siehe Offene Punkte).

### 3.4 `kapitel/NNN.json`

Dateiname: nullengefüllt dreistellig nach `number` (`047.json`). Umnummerierung benennt Dateien um.

```json
{
  "schema_version": 1,
  "id": "ch-047",
  "number": 47,
  "title": "string",
  "strand_id": "strand-… | null",
  "arc_id": "arc-… | null",
  "pov_character_id": "char-… | null",
  "time_label": "string",
  "place_id": "place-… | null",
  "function": "string",
  "status": "empty | summary | beats | prose | reviewed",
  "sort": 47,
  "documents": {
    "summary": {
      "version": 1,
      "content": "markdown",
      "dirty": false,
      "updated": "ISO-8601",
      "model_used": null
    },
    "beats": { "version": 1, "content": "", "dirty": false, "updated": "ISO-8601", "model_used": null },
    "prose": {
      "version": 1,
      "file": "047.prosa.md",
      "sha256": "hex",
      "words": 0,
      "dirty": false,
      "updated": "ISO-8601",
      "model_used": null
    },
    "review": {
      "version": 0,
      "file": "047.lektorat.md",
      "sha256": null,
      "dirty": false,
      "updated": null,
      "model_used": null
    }
  },
  "cliffhanger": {
    "text": "string",
    "type": "string",
    "strength": 0
  },
  "question_event_refs": [
    { "question_id": "q-…", "event_id": "qe-…" }
  ],
  "character_beats": [
    {
      "id": "cb-…",
      "character_id": "char-…",
      "arc_position": "string",
      "change": "string",
      "emotional_state": "string",
      "decision": "string",
      "cost": "string",
      "notes": "string",
      "learns": [
        {
          "id": "ke-…",
          "fact": "string",
          "source": "string",
          "certainty": "vermutet | weiss | falsch_informiert"
        }
      ],
      "relationships": [
        {
          "id": "rb-…",
          "character_b_id": "char-…",
          "change": "string",
          "new_state": "string"
        }
      ]
    }
  ]
}
```

**Hinweis zu Frage-Events:** Kanonisch in `fragen.json`. Kapitel speichert nur Refs zur schnellen Navigation; beim Schreiben eines Events werden beide Dateien aktualisiert (Transaktion: beide atomar, dann Index).

### 3.5 Prosa-/Lektorat-Markdown

```markdown
---
schema_version: 1
chapter_id: ch-047
layer: prose
version: 12
author: human
updated: 2026-…
---

Fließtext…
```

### 3.6 Vollbackup-Export (eine Datei)

```json
{
  "schema_version": 1,
  "exported_at": "ISO-8601",
  "project": { /* projekt.json */ },
  "structure": { /* struktur.json */ },
  "questions": { /* fragen.json */ },
  "chapters": [
    {
      "meta": { /* kapitel/NNN.json ohne eingebetteten prose-Inhalt */ },
      "prose_md": "vollständiger MD-String oder null",
      "review_md": "… oder null"
    }
  ],
  "versions": [
    {
      "document_ref": { "owner": "chapter|arc|project", "owner_id": "…", "layer": "prose" },
      "version": 12,
      "author": "human",
      "created": "ISO-8601",
      "content_md": "…"
    }
  ]
}
```

**Round-Trip-Akzeptanz:** Export → leeren Ordner Reimport → erneuter Export ist **kanonisch gleich** nach Normalisierung (JSON-Key-Sortierung, LF, keine flüchtigen Index-Felder). Bitweise Identität der normalisierten Serialisierung.

---

## 4. SQLite-Indexschema

Alle Tabellen tragen `project_id` wo sinnvoll. PK = String-ID wie in JSON. SQLite speichert **keine** abweichende Semantik — nur Index/Suchfelder + denormalisierte `content_md` für schnelles Lesen (bei Rebuild aus Dateien).

```sql
-- Kern
project(id TEXT PK, title, premise, genre, audience, logline, themes_json,
        style_sample, target_wordcount, pov_default, tense,
        folder_path, created, updated)

setting(project_id, key, value_int, value_text, PRIMARY KEY(project_id, key))
setting_rubric(project_id, key, bands_json, PRIMARY KEY(project_id, key))

strand(id, project_id, name, color, pov_character_id, description, sort)
character(id, project_id, name, role, age, voice, goal, secret, arc, notes)
place(id, project_id, name, description)
canon_fact(id, project_id, key, value, unit, scope, locked, source_chapter_id)

arc(id, project_id, strand_id, level, title, body, sort, status)
chapter(id, project_id, strand_id, arc_id, number, title, pov_character_id,
        time_label, place_id, function, status, sort)

document(id, project_id, chapter_id, arc_id, owner_kind, -- project|arc|chapter
         layer, -- summary|beats|prose|review|arc_body|project_core
         content_md, file_relpath, sha256, words, version,
         model_used, dirty, updated)

document_version(id, document_id, version, content_md, author, created)

suggestion(id, document_id, content_md, model, prompt_id, tokens_in,
           tokens_out, cost, latency_ms, status, created)
-- status: open|accepted|merged|rejected — Phase 2; Tabelle Phase 1 anlegen, API später

question(id, project_id, label, type, strand_id, importance, status,
         opened_chapter_id, closed_chapter_id, planned_close_arc_id, notes)
question_event(id, question_id, chapter_id, kind, note, sort)

cliffhanger(chapter_id PK, text, type, strength)

character_beat(id, chapter_id, character_id, arc_position, change,
               emotional_state, decision, cost, notes)
knowledge_event(id, chapter_id, character_id, fact, source, certainty)
relationship_beat(id, chapter_id, character_a_id, character_b_id,
                  change, new_state)

prompt_template(id, project_id NULL, layer, action, system_md, user_md, version)
model_profile(id, name, provider, model_id, base_url, temperature, max_tokens,
              context_budget, timeout_s, role_tags_json,
              fallback_profile_id, last_health_ok, last_health_ts)
run_log(id, ts, provider, model, purpose, tokens_in, tokens_out, cost, ok, error)

-- Indizes
CREATE INDEX idx_chapter_project_sort ON chapter(project_id, sort);
CREATE INDEX idx_chapter_strand ON chapter(project_id, strand_id);
CREATE INDEX idx_qe_chapter ON question_event(chapter_id);
CREATE INDEX idx_ke_char_chapter ON knowledge_event(character_id, chapter_id);
CREATE INDEX idx_doc_owner ON document(chapter_id, layer);
```

**Document-ID-Konvention:** `{owner_id}:{layer}` z. B. `ch-047:prose`, `arc-3:arc_body`, `proj-x:project_core`.

---

## 5. Domänenservices (Phase 1)

| Service | Verantwortung | Tests |
|---|---|---|
| `ProjectStore` | Ordner anlegen, laden, speichern, mtime-Check | Ja |
| `Indexer` | Ordner → SQLite rebuild; inkrementelles Update nach Write | Round-Trip |
| `ChapterService` | CRUD, reorder (DnD → sort), strand assign, status ableiten | Ja |
| `DocumentService` | Layer speichern, Version anlegen (`author=human`), dirty setzen | Ja |
| `DirtyPropagator` | Parent-Save → abhängige Docs `dirty=1` (Regeln unten) | Ja |
| `QuestionService` | Events, aggregierter Status; `open_at(chapter)` | Ja |
| `KnowledgeService` | kumuliert bis Kapitel N (nach Lesereihenfolge `sort`) | Ja |
| `TensionAnalytics` | Kurve, Matrix, Finale-Checkliste | Ja |
| `ImportExport` | MD-Ordner, JSON-Vollbackup, DOCX/MD-Export | Round-Trip |
| `WordCount` | Kapitel / Strang / Projekt vs. Ziel | Ja |

### 5.1 Dirty-Propagation (ohne LLM)

| Geändert | Markiert dirty |
|---|---|
| `projekt.json` Kern/Regler/Kanon | alle arc-Dokumente; alle chapter summary/beats/prose |
| Arc body | chapters mit `arc_id`; deren summary/beats/prose |
| Chapter summary | beats + prose desselben Kapitels |
| Chapter beats | prose desselben Kapitels |
| Prose / Review | nichts abwärts (heilig nach unten); optional Vorgänger-Warnung nicht dirty |

`dirty` zurücksetzen: manuell „ignorieren“ oder nach erfolgreichem Abgleich (Phase 4 Audit) / explizitem Speichern des Kind-Dokuments mit Flag `clear_dirty`.

### 5.2 Offene Fragen bei Kapitel N

Eingabe: alle Events, Kapitel sortiert nach `sort`.  
Für Frage Q: betrachte Events mit `chapter.sort <= N.sort` (bzw. `number` wenn Zeitachsenmodus — siehe Offene Punkte). Letztes Event bestimmt Zustand. Offen wenn kind ∈ {gestellt, verschaerft, teilbeantwortet, falsche_Fahrte}.

### 5.3 Wissensstand Figur F bei Kapitel N

Alle `knowledge_event` für F mit `chapter.sort <= N.sort`. Bei gleichem `fact`-Schlüssel (normalisiert) gewinnt das späteste Event. Panel: Liste „weiß/vermutet/falsch_informiert“. „Weiß noch nicht“ = optionale Fakten aus Kanon/`learns` anderer Figuren, die F nicht hat — **Phase 1:** nur Anzeige der positiven Wissensliste + manuell gepflegte „offene Wissenslücken“ entfallen; Negativliste nur wenn später Kanon-Keys verknüpft werden (Offener Punkt).

### 5.4 Kapitelstatus

Abgeleitet:  
`empty` → kein summary; `summary` → summary non-empty; `beats` → beats non-empty; `prose` → prose words > 0; `reviewed` → review-Datei vorhanden. Höchster erreichter Level gewinnt.

---

## 6. API-Endpunkte

Basis: `/api`. Alle projektbezogenen Routen unter `/api/projects/{project_id}/…`.

### 6.1 Projekte & Index

| Method | Path | Zweck |
|---|---|---|
| GET | `/api/projects` | Liste (id, title, updated, wordcount) |
| POST | `/api/projects` | Anlegen `{title, slug?}` → Ordner + Seed-Regler |
| GET | `/api/projects/{id}` | Projektkern inkl. strands/characters/places/canon/settings |
| PATCH | `/api/projects/{id}` | Kernfelder |
| DELETE | `/api/projects/{id}` | Ordner löschen (Bestätigung Query `confirm=true`) |
| POST | `/api/projects/{id}/rebuild-index` | Vollständiger Reindex |
| GET | `/api/projects/{id}/health` | mtime-Drift, chapter count, dirty count |

### 6.2 Regler & Rubriken

| Method | Path | Zweck |
|---|---|---|
| GET/PUT | `/settings` | alle Regler |
| GET/PUT | `/setting-rubrics` | Rubriktexte |

### 6.3 Stränge, Figuren, Orte, Kanon

| Method | Path | Zweck |
|---|---|---|
| CRUD | `/strands`, `/strands/{id}` | inkl. Reorder `PUT /strands/reorder` |
| CRUD | `/characters`, `/characters/{id}` | |
| CRUD | `/places`, `/places/{id}` | |
| CRUD | `/canon-facts`, `/canon-facts/{id}` | |

### 6.4 Arcs (Ebene 2)

| Method | Path | Zweck |
|---|---|---|
| GET/POST | `/arcs` | |
| GET/PATCH/DELETE | `/arcs/{id}` | |
| PUT | `/arcs/reorder` | `{ids: []}` |
| GET/PUT | `/arcs/{id}/document` | body speichern → Version |

### 6.5 Kapitel (Ebene 3–5)

| Method | Path | Zweck |
|---|---|---|
| GET | `/chapters` | Query: `strand_id`, `order=sort\|time` |
| POST | `/chapters` | anlegen |
| POST | `/chapters/bulk` | n Kapitel anlegen (Akzeptanz: 60) |
| GET/PATCH/DELETE | `/chapters/{id}` | Metadaten |
| PUT | `/chapters/reorder` | DnD: `{ids: []}` in neuer Reihenfolge |
| GET | `/chapters/{id}/documents/{layer}` | `summary\|beats\|prose\|review` |
| PUT | `/chapters/{id}/documents/{layer}` | speichern + optional neue Version |
| GET | `/chapters/{id}/documents/{layer}/versions` | Historie |
| POST | `/chapters/{id}/documents/{layer}/versions` | Snapshot erzwingen |
| GET/PUT | `/chapters/{id}/cliffhanger` | |
| POST | `/chapters/{id}/dirty/clear` | dirty-Flags dieses Kapitels |

### 6.6 Register

| Method | Path | Zweck |
|---|---|---|
| CRUD | `/questions`, `/questions/{id}` | |
| POST | `/questions/{id}/events` | Event an Kapitel |
| PATCH/DELETE | `/questions/{id}/events/{event_id}` | |
| GET | `/analytics/questions/open-at/{chapter_id}` | berechnete offene Fragen |
| GET | `/analytics/questions/curve` | Spannungskurve |
| GET | `/analytics/questions/matrix` | Frage × Kapitel |
| GET | `/analytics/questions/checklist` | ungelöst vor Finale |
| CRUD | `/chapters/{id}/character-beats` | inkl. nested learns/relationships |
| GET | `/analytics/knowledge/{character_id}` | Query `as_of_chapter_id` |
| GET | `/analytics/relationships/{a}/{b}` | Verlauf |

### 6.7 Import / Export

| Method | Path | Zweck |
|---|---|---|
| POST | `/export/json` | Vollbackup Download |
| POST | `/export/markdown` | Ordner/Zip |
| POST | `/export/docx` | DOCX |
| POST | `/import/json` | Upload Vollbackup |
| POST | `/import/markdown` | Upload Zip/Ordner-Manifest |

Phase-1-Import: **ohne** Modell-Befüllung der Register (optionaler Flag wird ignoriert bzw. 501 bis Phase 2).

### 6.8 Phase 2 (implementiert)

| Method | Path | Zweck |
|---|---|---|
| GET/CRUD | `/model-profiles` | |
| POST | `/model-profiles/{id}/health` | |
| GET | `/model-profiles/{id}/models` | LM Studio `/v1/models` Proxy |
| GET | `/prompt-templates` | |
| POST | `/projects/{id}/compile-context` | Phase-2-Stub, editierbar |
| POST | `/projects/{id}/suggestions` | start generation (SSE oder sync) |
| POST | `/projects/{id}/suggestions/{id}/accept\|reject\|refine\|merge-paragraphs` | |
| GET | `/projects/{id}/run-log` | Kosten/Latenz |
| POST | `/projects/{id}/warmup` | LM Studio Modell laden |

---

## 7. Frontend (Phase 1)

### 7.1 Layout

```
┌────────────┬──────────────────────────────┬─────────────────┐
│ Navigator  │  Editor                      │ Assistenz       │
│ Global     │  Ebene 1–5 Tabs/Views        │ Versionen       │
│ Struktur   │  TipTap (prose) / MD-Textarea│ Wissenspanel    │
│ Kapitel●○  │  Register-Widgets am Kapitel │ Offene Fragen   │
│ Filter     │                              │ Wortzähler      │
└────────────┴──────────────────────────────┴─────────────────┘
```

- Statuspunkte: empty / summary / beats / prose / reviewed  
- Dirty: gelb + Zähler in Kopfzeile  
- Strangfilter; Umschalter Lesereihenfolge ↔ `time_label`-Sortierung (lexikographisch Phase 1, siehe Offene Punkte)  
- Fokusmodus: Assistenz + Navigator einklappbar  
- DnD-Reorder im Navigator (Kapitel + Stränge)

### 7.2 Seiten / Views

1. Projektliste  
2. Workspace (3 Spalten)  
3. Global-Editor (Ebene 1 inkl. Regler/Rubriken/Figuren/Orte/Kanon)  
4. Struktur-Editor (Arcs)  
5. Kapitel-Editor (Metadaten + 3 Layer + Cliffhanger + Beats-Form)  
6. Analysen: Spannungskurve, Matrix, Checkliste, Beziehung  
7. Import/Export-Dialog  

Kein LLM-UI in Phase 1 außer deaktivierte Platzhalter-Nav „Assistenz (Phase 2)“ — **besser:** Spalte zeigt nur Register/Versionen/Wortzahl, keine Fake-Prompt-Controls.

---

## 8. Konfiguration (`.env`)

```
MW_DATA_DIR=./data/projects
MW_HOST=0.0.0.0
MW_PORT=8000
MW_CORS_ORIGINS=http://localhost:5173
# Phase 2+:
# ANTHROPIC_API_KEY=
# OPENAI_API_KEY=
# LM_STUDIO_BASE_URL=http://192.168.x.x:1234/v1
```

Schlüssel nie ans Frontend.

---

## 9. Testplan (verbindlich)

| Bereich | Abdeckung |
|---|---|
| Persistence | atomic write, migrate v1→v1 noop, rebuild nach Löschen von `index.sqlite` |
| Round-Trip | Export JSON → Reimport → Export normalisiert gleich |
| Dirty | Propagationstabelle §5.1 |
| Questions | `open_at` über Event-Sequenzen inkl. falsche_Fährte / fallengelassen |
| Knowledge | Kumulierung + Überschreiben gleichen Facts |
| Chapter reorder | sort stabil, Dateinamen folgen `number` |
| Performance Smoke | 60 Kapitel × ~4k Wörter laden < 3 s Kaltstart API (CI mit Fixture) |

Compiler- und Provider-Tests: **Phase 3 / 2**, Schnittstellen hier nur spezifiziert.

---

## 10. Phasen-Gate

| Phase | Liefergegenstand | Gate |
|---|---|---|
| **0** | Dieses `ARCHITECTURE.md` | **Freigabe durch dich** |
| **1** | Editor + Persistenz + Register + I/O | Akzeptanzkriterien Konzept |
| **2** | Provider + Suggestions + Diff | Generierung ohne Compiler-Budget |
| **3** | `compile_context` + Prompt-UI | Unit-Tests Compiler |
| **4** | Kanon-Audit + Dirty-Abgleich LLM | Report-Tabelle |
| **5** | Lektorat, Timeline-UX, Kosten, Batches | Komfort |

---

## 11. Offene Punkte (Freigabe nötig)

Bitte entscheiden / bestätigen:

1. **Repo-Inhalt:** Das GitHub-Repo enthält aktuell eine Nicepage-Website. Soll Phase 1 das Repo **ersetzen** (Website entfernen) oder in Unterordner `app/` neben der Site leben?  
   **Vorschlag:** Ersetzen; Website-Dateien löschen; neues Root für Backend/Frontend.

2. **Question.status vs. Events:** Soll `status` bei jedem Event automatisch gesetzt werden (gestellt→offen, beantwortet→beantwortet, …) oder nur manuell gepflegt werden?  
   **Vorschlag:** Automatisch aus letztem Event ableiten; manuelles Override-Feld `status_locked` optional weglassen bis Bedarf.

3. **Zeitachsen-Sortierung:** `time_label` ist Freitext („Tag 212, 04:10“). Phase-1-Sortierung lexikographisch, oder zusätzliches optionales Feld `time_sort` (ISO/int)?  
   **Vorschlag:** optionales `time_sort: string` (ISO-8601 oder zero-padded), UI sortiert danach wenn gesetzt, sonst `time_label`.

4. **„Weiß noch nicht“-Panel:** Nur positive Knowledge-Liste in Phase 1, oder Kanon-Keys als Soll-Wissen mit Diff?  
   **Vorschlag:** Phase 1 nur positiv; Negativliste in Phase 4 mit Kanon-Verknüpfung.

5. **Arc `body` vs. document:** Alias synchron halten (wie §3.2) OK?

6. **Kapitel-Dateinamen:** Umbenennung bei `number`-Änderung — OK, dass `sort` und `number` entkoppelt bleiben dürfen (DnD ändert nur `sort`)?  
   **Vorschlag:** DnD ändert `sort`; `number` bleibt bis explizitem „Nummern neu vergeben“.

7. **Sprachen-UI:** Deutsch (Konzept) als UI-Sprache Phase 1?

8. **Auth:** Einzelnutzer LAN — bewusst **keine** Auth in Phase 1?

9. **Produktname im UI:** „Manuskript-Werkbank“ final oder anderer Anzeigename?

Nach Freigabe (Antwort auf die Punkte oben genügt) beginnt die Implementierung von Phase 1 ohne LLM-Code.

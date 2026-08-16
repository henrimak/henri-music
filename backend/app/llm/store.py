from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from app.persistence.io import SCHEMA_VERSION, atomic_write_json, new_id, read_json, utc_now


DEFAULT_PROFILES = [
    {
        "id": "profile-ideation-local",
        "name": "Lokal Ideation",
        "provider": "lmstudio",
        "model_id": "local-model",
        "base_url": "http://127.0.0.1:1234/v1",
        "temperature": 0.9,
        "max_tokens": 2048,
        "context_budget": 8192,
        "timeout_s": 600,
        "role_tags": ["ideation", "audit"],
        "fallback_profile_id": None,
        "last_health_ok": None,
        "last_health_ts": None,
    },
    {
        "id": "profile-structure-openai",
        "name": "OpenAI Structure",
        "provider": "openai",
        "model_id": "gpt-4o",
        "base_url": "https://api.openai.com/v1",
        "temperature": 0.5,
        "max_tokens": 4096,
        "context_budget": 60000,
        "timeout_s": 120,
        "role_tags": ["structure"],
        "fallback_profile_id": "profile-ideation-local",
        "last_health_ok": None,
        "last_health_ts": None,
    },
    {
        "id": "profile-prose-anthropic",
        "name": "Claude Prose",
        "provider": "anthropic",
        "model_id": "claude-sonnet-4-20250514",
        "base_url": "https://api.anthropic.com",
        "temperature": 0.7,
        "max_tokens": 8192,
        "context_budget": 60000,
        "timeout_s": 180,
        "role_tags": ["prose", "editor"],
        "fallback_profile_id": "profile-structure-openai",
        "last_health_ok": None,
        "last_health_ts": None,
    },
]

DEFAULT_PROMPTS = [
    {
        "id": "prompt-summary-generate",
        "project_id": None,
        "layer": "summary",
        "action": "generate",
        "role_tag": "structure",
        "system_md": "Du bist Dramaturg:in. Schreibe knappe Kapitelübersichten (2–3 Sätze) auf Deutsch. Keine Meta-Kommentare.",
        "user_md": "Kontext:\n{{context}}\n\nAktueller Stand:\n{{current}}\n\nSchreibe eine verbesserte Kapitelübersicht.",
        "version": 1,
    },
    {
        "id": "prompt-beats-generate",
        "project_id": None,
        "layer": "beats",
        "action": "generate",
        "role_tag": "structure",
        "system_md": "Du bist Story-Editor:in. Liefere Szenen-Beats: Ziel / Hindernis / Wendung / Ausgang. Deutsch, stichpunktartig.",
        "user_md": "Kontext:\n{{context}}\n\nAktuelle Beats:\n{{current}}\n\nSchreibe ausgearbeitete Beats.",
        "version": 1,
    },
    {
        "id": "prompt-prose-generate",
        "project_id": None,
        "layer": "prose",
        "action": "generate",
        "role_tag": "prose",
        "system_md": "Du bist Romanautor:in. Schreibe literarische Prosa auf Deutsch. Keine Erklärungen außerhalb des Textes.",
        "user_md": "Kontext:\n{{context}}\n\nBisheriger Text:\n{{current}}\n\nSchreibe den Kapiteltext weiter bzw. aus.",
        "version": 1,
    },
    {
        "id": "prompt-summary-critique",
        "project_id": None,
        "layer": "summary",
        "action": "critique",
        "role_tag": "audit",
        "system_md": "Du bist Lektor:in. Liste Schwächen, Logiklücken und unaufgelöste Setups. Kein Umschreiben.",
        "user_md": "Kontext:\n{{context}}\n\nText:\n{{current}}\n\nKritikpunkte als Liste.",
        "version": 1,
    },
    {
        "id": "prompt-beats-critique",
        "project_id": None,
        "layer": "beats",
        "action": "critique",
        "role_tag": "audit",
        "system_md": "Du bist Lektor:in. Liste Schwächen in den Beats. Kein Umschreiben.",
        "user_md": "Kontext:\n{{context}}\n\nBeats:\n{{current}}\n\nKritikpunkte als Liste.",
        "version": 1,
    },
    {
        "id": "prompt-prose-critique",
        "project_id": None,
        "layer": "prose",
        "action": "critique",
        "role_tag": "audit",
        "system_md": "Du bist Lektor:in. Liste stilistische und dramaturgische Schwächen. Kein Umschreiben.",
        "user_md": "Kontext:\n{{context}}\n\nProsa:\n{{current}}\n\nKritikpunkte als Liste.",
        "version": 1,
    },
    {
        "id": "prompt-refine",
        "project_id": None,
        "layer": "*",
        "action": "refine",
        "role_tag": "prose",
        "system_md": "Du überarbeitest einen bestehenden Modellvorschlag anhand der Kritik. Gib nur den neuen Text aus.",
        "user_md": "Kontext:\n{{context}}\n\nAktueller Dokumentstand:\n{{current}}\n\nBisheriger Vorschlag:\n{{suggestion}}\n\nKritik:\n{{critique}}\n\nÜberarbeiteter Vorschlag:",
        "version": 1,
    },
]


class AppConfigStore:
    """Global model profiles + prompt templates (JSON under data/app)."""

    def __init__(self, data_dir: Path):
        self.root = Path(data_dir).resolve().parent / "app"
        self.root.mkdir(parents=True, exist_ok=True)
        self.profiles_path = self.root / "model_profiles.json"
        self.prompts_path = self.root / "prompt_templates.json"
        self._ensure_defaults()

    def _ensure_defaults(self) -> None:
        if not self.profiles_path.exists():
            atomic_write_json(
                self.profiles_path,
                {"schema_version": SCHEMA_VERSION, "profiles": DEFAULT_PROFILES},
            )
        if not self.prompts_path.exists():
            atomic_write_json(
                self.prompts_path,
                {"schema_version": SCHEMA_VERSION, "templates": DEFAULT_PROMPTS},
            )

    def list_profiles(self) -> list[dict[str, Any]]:
        return list(read_json(self.profiles_path).get("profiles", []))

    def save_profiles(self, profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
        atomic_write_json(
            self.profiles_path,
            {"schema_version": SCHEMA_VERSION, "profiles": profiles, "updated": utc_now()},
        )
        return profiles

    def get_profile(self, profile_id: str) -> dict[str, Any]:
        for p in self.list_profiles():
            if p["id"] == profile_id:
                return p
        raise KeyError(profile_id)

    def upsert_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        profiles = self.list_profiles()
        for i, p in enumerate(profiles):
            if p["id"] == profile["id"]:
                profiles[i] = profile
                self.save_profiles(profiles)
                return profile
        profiles.append(profile)
        self.save_profiles(profiles)
        return profile

    def delete_profile(self, profile_id: str) -> None:
        profiles = [p for p in self.list_profiles() if p["id"] != profile_id]
        self.save_profiles(profiles)

    def list_prompts(self, project_id: Optional[str] = None) -> list[dict[str, Any]]:
        templates = read_json(self.prompts_path).get("templates", [])
        if project_id is None:
            return templates
        return [t for t in templates if t.get("project_id") in (None, project_id)]

    def find_prompt(self, *, layer: str, action: str, project_id: Optional[str] = None) -> dict[str, Any]:
        templates = self.list_prompts(project_id)
        # prefer project-specific
        for t in templates:
            if t.get("project_id") == project_id and t.get("layer") == layer and t.get("action") == action:
                return t
        for t in templates:
            if t.get("project_id") is None and t.get("layer") == layer and t.get("action") == action:
                return t
        for t in templates:
            if t.get("layer") == "*" and t.get("action") == action:
                return t
        raise KeyError(f"No prompt for layer={layer} action={action}")


def append_llm_log(folder: Path, entry: dict[str, Any]) -> None:
    path = folder / "logs" / "llm.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_suggestions(folder: Path) -> list[dict[str, Any]]:
    path = folder / "suggestions.json"
    if not path.exists():
        return []
    return list(read_json(path).get("suggestions", []))


def save_suggestions(folder: Path, suggestions: list[dict[str, Any]]) -> None:
    atomic_write_json(
        folder / "suggestions.json",
        {"schema_version": SCHEMA_VERSION, "suggestions": suggestions, "updated": utc_now()},
    )


def upsert_suggestion(folder: Path, suggestion: dict[str, Any]) -> dict[str, Any]:
    items = load_suggestions(folder)
    for i, s in enumerate(items):
        if s["id"] == suggestion["id"]:
            items[i] = suggestion
            save_suggestions(folder, items)
            return suggestion
    items.append(suggestion)
    save_suggestions(folder, items)
    return suggestion


def get_suggestion(folder: Path, suggestion_id: str) -> dict[str, Any]:
    for s in load_suggestions(folder):
        if s["id"] == suggestion_id:
            return s
    raise FileNotFoundError(suggestion_id)


def estimate_cost(provider: str, tokens_in: int, tokens_out: int) -> float:
    # rough USD estimates; local = 0
    rates = {
        "openai": (0.0025, 0.01),  # per 1k
        "anthropic": (0.003, 0.015),
        "lmstudio": (0.0, 0.0),
    }
    ain, aout = rates.get(provider, (0.0, 0.0))
    return (tokens_in / 1000.0) * ain + (tokens_out / 1000.0) * aout


def render_template(template: str, variables: dict[str, str]) -> str:
    out = template
    for k, v in variables.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def build_simple_context(
    projekt: dict[str, Any],
    *,
    chapter: Optional[dict[str, Any]] = None,
    extra: str = "",
) -> str:
    """Phase-2 stub context (full compiler comes in Phase 3)."""
    settings = projekt.get("settings") or []
    rubrics = {r["key"]: r.get("bands", []) for r in projekt.get("setting_rubrics") or []}
    directives = []
    for s in settings:
        key = s.get("key")
        val = s.get("value_int")
        if val is None or key not in rubrics:
            continue
        for band in rubrics[key]:
            if int(band["min"]) <= int(val) <= int(band["max"]):
                directives.append(f"- {key}: {band['directive']}")
                break
    parts = [
        f"# Projekt: {projekt.get('title')}",
        f"Prämisse: {projekt.get('premise') or '—'}",
        f"Genre: {projekt.get('genre') or '—'}",
        f"Logline: {projekt.get('logline') or '—'}",
        f"Stilprobe:\n{projekt.get('style_sample') or '—'}",
        "## Regler-Direktiven",
        "\n".join(directives) or "—",
    ]
    if chapter:
        parts.append(
            f"## Kapitel {chapter.get('number')}: {chapter.get('title')}\n"
            f"Funktion: {chapter.get('function') or '—'}\n"
            f"Zeit: {chapter.get('time_label') or '—'}"
        )
        summary = (chapter.get("documents") or {}).get("summary", {}).get("content") or ""
        beats = (chapter.get("documents") or {}).get("beats", {}).get("content") or ""
        if summary:
            parts.append(f"## Übersicht\n{summary}")
        if beats:
            parts.append(f"## Beats\n{beats}")
    if extra:
        parts.append(extra)
    return "\n\n".join(parts)


def new_suggestion_id() -> str:
    return new_id("sug")

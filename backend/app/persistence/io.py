from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import string
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1

DEFAULT_SETTINGS = [
    "technische_tiefe",
    "pace",
    "spannung",
    "emotionale_bindung",
    "erzaehldistanz",
    "humor",
    "dialoganteil",
    "explizitheit",
    "satzlaengenvarianz",
]

DEFAULT_RUBRICS: dict[str, list[dict[str, Any]]] = {
    "technische_tiefe": [
        {"min": 0, "max": 2, "directive": "Keine Fachbegriffe; Alltagssprache."},
        {"min": 3, "max": 7, "directive": "Begriffe fallen, werden nicht erklärt; Physik plausibel."},
        {"min": 8, "max": 10, "directive": "Konkrete Zahlenwerte, Herleitungen, Jargon ohne Erklärung."},
    ],
    "pace": [
        {"min": 0, "max": 2, "directive": "Lange Szenen, Reflexion dominiert."},
        {"min": 3, "max": 7, "directive": "Szenenwechsel alle ~800 Wörter."},
        {"min": 8, "max": 10, "directive": "Kurze Szenen, Schnitt mitten in der Bewegung, Ellipsen."},
    ],
    "spannung": [
        {"min": 0, "max": 2, "directive": "Fragen werden zeitnah beantwortet."},
        {"min": 3, "max": 7, "directive": "Etwa eine offene Frage pro Kapitel."},
        {"min": 8, "max": 10, "directive": "Jedes Kapitel endet auf Umschlag; ≥3 unaufgelöste Setups."},
    ],
    "emotionale_bindung": [
        {"min": 0, "max": 2, "directive": "Äußere Beobachtung, kaum Innensicht."},
        {"min": 3, "max": 7, "directive": "Innensicht an Wendepunkten."},
        {"min": 8, "max": 10, "directive": "Durchgehend körperliche Reaktion + Innenmonolog, freie indirekte Rede."},
    ],
    "erzaehldistanz": [
        {"min": 0, "max": 2, "directive": "Auktorial, weit."},
        {"min": 3, "max": 7, "directive": "Personal."},
        {"min": 8, "max": 10, "directive": "Tiefe 3. Person, Wahrnehmungsfilter."},
    ],
    "humor": [
        {"min": 0, "max": 2, "directive": "Kein Humor; ernst gehalten."},
        {"min": 3, "max": 7, "directive": "Gelegentliche Ironie und trockener Witz."},
        {"min": 8, "max": 10, "directive": "Humor als Stilmittel, Wortspiele und Situationskomik."},
    ],
    "dialoganteil": [
        {"min": 0, "max": 2, "directive": "Kaum Dialog; erzählender Fließtext."},
        {"min": 3, "max": 7, "directive": "Ausgewogener Dialoganteil."},
        {"min": 8, "max": 10, "directive": "Dialoggetrieben; knappe Beats dazwischen."},
    ],
    "explizitheit": [
        {"min": 0, "max": 2, "directive": "Andeutungen statt direkter Darstellung."},
        {"min": 3, "max": 7, "directive": "Klare, maßvolle Darstellung."},
        {"min": 8, "max": 10, "directive": "Explizit und detailliert."},
    ],
    "satzlaengenvarianz": [
        {"min": 0, "max": 2, "directive": "Gleichmäßige Satzlängen."},
        {"min": 3, "max": 7, "directive": "Moderate Variation."},
        {"min": 8, "max": 10, "directive": "Starke Satzlängenvarianz; Stakkato neben Perioden."},
    ],
}

QUESTION_EVENT_KINDS = (
    "gestellt",
    "verschaerft",
    "teilbeantwortet",
    "falsche_Fahrte",
    "beantwortet",
    "fallengelassen",
)

OPEN_EVENT_KINDS = {"gestellt", "verschaerft", "teilbeantwortet", "falsche_Fahrte"}
CLOSED_EVENT_KINDS = {"beantwortet", "fallengelassen"}

STATUS_FROM_EVENT = {
    "gestellt": "offen",
    "verschaerft": "offen",
    "teilbeantwortet": "teilweise",
    "falsche_Fahrte": "offen",
    "beantwortet": "beantwortet",
    "fallengelassen": "fallengelassen",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return f"{prefix}-{''.join(secrets.choice(alphabet) for _ in range(10))}"


def slugify(text: str) -> str:
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9äöüß]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s or "projekt"


def sha256_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def word_count(text: str) -> int:
    if not text or not text.strip():
        return 0
    return len(re.findall(r"\S+", text))


def chapter_filename(number: int) -> str:
    return f"{number:03d}.json"


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_write_json(path: Path, data: Any) -> None:
    content = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    atomic_write_text(path, content)


def read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def normalize_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"

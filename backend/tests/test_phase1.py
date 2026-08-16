from __future__ import annotations

from pathlib import Path

import pytest

from app.persistence.store import ProjectStore
from app.services.knowledge import knowledge_at
from app.services.questions import open_questions_at, question_matrix, tension_curve
from app.persistence.io import normalize_json
import json


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path)


def test_create_and_rebuild(store: ProjectStore):
    projekt = store.create_project("Testroman")
    folder = store.project_path(projekt["id"])
    sqlite = store.sqlite_path(folder)
    assert sqlite.exists()
    sqlite.unlink()
    store.rebuild_index(folder)
    assert sqlite.exists()
    assert store.load_projekt(folder)["id"] == projekt["id"]


def test_round_trip_export_import(store: ProjectStore):
    projekt = store.create_project("Roundtrip")
    folder = store.project_path(projekt["id"])

    # strands + characters
    projekt = store.load_projekt(folder)
    projekt["strands"] = [
        {"id": "strand-a", "name": "A", "color": "#111111", "pov_character_id": None, "description": "", "sort": 0},
        {"id": "strand-b", "name": "B", "color": "#222222", "pov_character_id": None, "description": "", "sort": 1},
        {"id": "strand-c", "name": "C", "color": "#333333", "pov_character_id": None, "description": "", "sort": 2},
    ]
    projekt["characters"] = [
        {"id": f"char-{i}", "name": f"Figur {i}", "role": "", "age": None, "voice": "", "goal": "", "secret": "", "arc": "", "notes": ""}
        for i in range(10)
    ]
    store.save_projekt(folder, projekt, mark_dirty_children=False)

    for i in range(1, 6):
        ch = {
            "schema_version": 1,
            "id": f"ch-{i:03d}",
            "number": i,
            "title": f"Kap {i}",
            "strand_id": "strand-a" if i % 2 else "strand-b",
            "arc_id": None,
            "pov_character_id": "char-0",
            "time_label": f"Tag {i}",
            "time_sort": f"2020-01-{i:02d}",
            "place_id": None,
            "function": "",
            "status": "empty",
            "sort": i - 1,
        }
        store.save_chapter(folder, ch)
        _, chapter = store.load_chapter(folder, ch["id"])
        store.write_layer_content(folder, chapter, "summary", f"Zusammenfassung {i}")
        _, chapter = store.load_chapter(folder, ch["id"])
        store.write_layer_content(folder, chapter, "beats", f"Beats {i}")
        _, chapter = store.load_chapter(folder, ch["id"])
        store.write_prose(folder, chapter, f"Prosa Wort eins zwei drei {i}\n\nAbsatz zwei.")

    exported = store.export_full_json(folder)
    e1 = dict(exported)
    e1.pop("exported_at", None)

    store2 = ProjectStore(store.data_dir.parent / "import_target")
    imported = store2.import_full_json(exported)
    folder2 = store2.project_path(imported["id"])
    exported2 = store2.export_full_json(folder2)
    e2 = dict(exported2)
    e2.pop("exported_at", None)
    assert normalize_json(_strip_volatile(e1)) == normalize_json(_strip_volatile(e2))


def _strip_volatile(data: dict) -> dict:
    raw = json.loads(normalize_json(data))
    raw.pop("exported_at", None)
    return raw


def test_dirty_propagation(store: ProjectStore):
    projekt = store.create_project("Dirty")
    folder = store.project_path(projekt["id"])
    ch = {
        "schema_version": 1,
        "id": "ch-001",
        "number": 1,
        "title": "Eins",
        "strand_id": None,
        "arc_id": None,
        "pov_character_id": None,
        "time_label": "",
        "time_sort": None,
        "place_id": None,
        "function": "",
        "status": "empty",
        "sort": 0,
    }
    store.save_chapter(folder, ch)
    _, chapter = store.load_chapter(folder, "ch-001")
    store.write_layer_content(folder, chapter, "summary", "S")
    _, chapter = store.load_chapter(folder, "ch-001")
    store.write_layer_content(folder, chapter, "beats", "B")
    _, chapter = store.load_chapter(folder, "ch-001")
    store.write_prose(folder, chapter, "Prosa")

    _, chapter = store.load_chapter(folder, "ch-001")
    # clear dirties from creation path
    for layer in ("summary", "beats", "prose"):
        chapter["documents"][layer]["dirty"] = False
    store._write_chapter_file(folder, chapter)

    _, chapter = store.load_chapter(folder, "ch-001")
    store.write_layer_content(folder, chapter, "summary", "S2")
    _, chapter = store.load_chapter(folder, "ch-001")
    assert chapter["documents"]["beats"]["dirty"] is True
    assert chapter["documents"]["prose"]["dirty"] is True


def test_open_questions_and_curve(store: ProjectStore):
    projekt = store.create_project("Fragen")
    folder = store.project_path(projekt["id"])
    for i in range(1, 4):
        store.save_chapter(
            folder,
            {
                "schema_version": 1,
                "id": f"ch-{i}",
                "number": i,
                "title": f"K{i}",
                "strand_id": None,
                "arc_id": None,
                "pov_character_id": None,
                "time_label": "",
                "time_sort": None,
                "place_id": None,
                "function": "",
                "status": "empty",
                "sort": i - 1,
            },
        )
    fragen = {
        "schema_version": 1,
        "project_id": projekt["id"],
        "questions": [
            {
                "id": "q-1",
                "label": "Wer sendet?",
                "type": "Raetsel",
                "strand_id": None,
                "importance": 3,
                "status": "offen",
                "opened_chapter_id": "ch-1",
                "closed_chapter_id": None,
                "planned_close_arc_id": None,
                "notes": "",
                "events": [
                    {"id": "qe-1", "chapter_id": "ch-1", "kind": "gestellt", "note": "", "sort": 0},
                    {"id": "qe-2", "chapter_id": "ch-2", "kind": "verschaerft", "note": "", "sort": 0},
                    {"id": "qe-3", "chapter_id": "ch-3", "kind": "beantwortet", "note": "", "sort": 0},
                ],
            }
        ],
    }
    store.save_fragen(folder, fragen)
    chapters = store.list_chapters(folder)
    fragen = store.load_fragen(folder)
    assert len(open_questions_at(fragen, chapters, "ch-1")) == 1
    assert len(open_questions_at(fragen, chapters, "ch-2")) == 1
    assert len(open_questions_at(fragen, chapters, "ch-3")) == 0
    curve = tension_curve(fragen, chapters)
    assert curve[0]["open_count"] == 1
    assert curve[2]["open_count"] == 0
    matrix = question_matrix(fragen, chapters)
    assert matrix["rows"][0]["markers"]["ch-2"] == ["verschaerft"]


def test_knowledge_accumulation(store: ProjectStore):
    projekt = store.create_project("Wissen")
    folder = store.project_path(projekt["id"])
    for i in range(1, 4):
        ch = {
            "schema_version": 1,
            "id": f"ch-{i}",
            "number": i,
            "title": f"K{i}",
            "strand_id": None,
            "arc_id": None,
            "pov_character_id": None,
            "time_label": "",
            "time_sort": None,
            "place_id": None,
            "function": "",
            "status": "empty",
            "sort": i - 1,
            "character_beats": [],
        }
        if i == 1:
            ch["character_beats"] = [
                {
                    "id": "cb-1",
                    "character_id": "char-mara",
                    "arc_position": "",
                    "change": "",
                    "emotional_state": "",
                    "decision": "",
                    "cost": "",
                    "notes": "",
                    "learns": [
                        {"id": "ke-1", "fact": "Die Platte ist alt", "source": "Messung", "certainty": "weiss"}
                    ],
                    "relationships": [],
                }
            ]
        if i == 2:
            ch["character_beats"] = [
                {
                    "id": "cb-2",
                    "character_id": "char-mara",
                    "arc_position": "",
                    "change": "",
                    "emotional_state": "",
                    "decision": "",
                    "cost": "",
                    "notes": "",
                    "learns": [
                        {
                            "id": "ke-2",
                            "fact": "Die Platte ist alt",
                            "source": "Zweifel",
                            "certainty": "vermutet",
                        },
                        {"id": "ke-3", "fact": "Jakob lügt", "source": "Beobachtung", "certainty": "weiss"},
                    ],
                    "relationships": [],
                }
            ]
        store.save_chapter(folder, ch)

    chapters = store.list_chapters(folder)
    knows1 = knowledge_at(chapters, "char-mara", "ch-1")
    assert len(knows1) == 1
    knows2 = knowledge_at(chapters, "char-mara", "ch-2")
    assert len(knows2) == 2
    plate = next(k for k in knows2 if "platte" in k["fact"].lower())
    assert plate["certainty"] == "vermutet"
    knows3 = knowledge_at(chapters, "char-mara", "ch-3")
    assert len(knows3) == 2

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import folder_for, get_store
from app.persistence.io import new_id, utc_now, word_count
from app.schemas.dto import (
    ArcIn,
    ArcPatch,
    CanonFactIn,
    CanonFactPatch,
    CharacterBeatIn,
    CharacterIn,
    CharacterPatch,
    ChapterBulkIn,
    ChapterIn,
    ChapterPatch,
    CliffhangerIn,
    DocumentPut,
    PlaceIn,
    PlacePatch,
    ProjectCreate,
    ProjectPatch,
    QuestionEventIn,
    QuestionIn,
    QuestionPatch,
    ReorderIn,
    RubricItem,
    SettingItem,
    StrandIn,
    StrandPatch,
)
from app.services.analytics import dirty_count, project_wordcounts
from app.services.knowledge import knowledge_at, relationship_timeline
from app.services.questions import (
    open_questions_at,
    question_matrix,
    tension_curve,
    unanswered_checklist,
)

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return {"ok": True, "phase": 2}


@router.get("/projects")
def list_projects():
    store = get_store()
    out = []
    for folder in store.list_project_dirs():
        projekt = store.load_projekt(folder)
        chapters = store.list_chapters(folder)
        prose = {c["id"]: store.read_prose(folder, c) for c in chapters}
        wc = project_wordcounts(chapters, prose)
        out.append(
            {
                "id": projekt["id"],
                "title": projekt["title"],
                "updated": projekt.get("updated"),
                "wordcount": wc["total"],
                "chapter_count": len(chapters),
                "slug": folder.name,
            }
        )
    out.sort(key=lambda p: p.get("updated") or "", reverse=True)
    return out


@router.post("/projects")
def create_project(body: ProjectCreate):
    return get_store().create_project(body.title, body.slug)


@router.get("/projects/{project_id}")
def get_project(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    return store.load_projekt(folder)


@router.patch("/projects/{project_id}")
def patch_project(project_id: str, body: ProjectPatch):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    data = body.model_dump(exclude_unset=True)
    projekt.update(data)
    return store.save_projekt(folder, projekt, mark_dirty_children=True)


@router.delete("/projects/{project_id}")
def delete_project(project_id: str, confirm: bool = Query(False)):
    if not confirm:
        raise HTTPException(400, "confirm=true required")
    get_store().delete_project(project_id)
    return {"ok": True}


@router.post("/projects/{project_id}/rebuild-index")
def rebuild_index(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    store.rebuild_index(folder)
    return {"ok": True}


@router.get("/projects/{project_id}/health")
def project_health(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    chapters = store.list_chapters(folder)
    struktur = store.load_struktur(folder)
    prose = {c["id"]: store.read_prose(folder, c) for c in chapters}
    wc = project_wordcounts(chapters, prose)
    sqlite = store.sqlite_path(folder)
    return {
        "chapter_count": len(chapters),
        "dirty_count": dirty_count(chapters, struktur),
        "wordcount": wc["total"],
        "sqlite_exists": sqlite.exists(),
        "folder": str(folder),
    }


# --- settings ---


@router.get("/projects/{project_id}/settings")
def get_settings(project_id: str):
    return get_store().load_projekt(folder_for(project_id)).get("settings", [])


@router.put("/projects/{project_id}/settings")
def put_settings(project_id: str, body: list[SettingItem]):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    projekt["settings"] = [s.model_dump() for s in body]
    return store.save_projekt(folder, projekt)["settings"]


@router.get("/projects/{project_id}/setting-rubrics")
def get_rubrics(project_id: str):
    return get_store().load_projekt(folder_for(project_id)).get("setting_rubrics", [])


@router.put("/projects/{project_id}/setting-rubrics")
def put_rubrics(project_id: str, body: list[RubricItem]):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    projekt["setting_rubrics"] = [r.model_dump() for r in body]
    return store.save_projekt(folder, projekt)["setting_rubrics"]


# --- strands / characters / places / canon ---


def _crud_list_key(key: str):
    def list_items(project_id: str):
        return get_store().load_projekt(folder_for(project_id)).get(key, [])

    return list_items


@router.get("/projects/{project_id}/strands")
def list_strands(project_id: str):
    items = get_store().load_projekt(folder_for(project_id)).get("strands", [])
    return sorted(items, key=lambda x: x.get("sort", 0))


@router.post("/projects/{project_id}/strands")
def create_strand(project_id: str, body: StrandIn):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    item = {"id": new_id("strand"), **body.model_dump()}
    projekt.setdefault("strands", []).append(item)
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return item


@router.patch("/projects/{project_id}/strands/{strand_id}")
def patch_strand(project_id: str, strand_id: str, body: StrandPatch):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    for s in projekt.get("strands", []):
        if s["id"] == strand_id:
            s.update(body.model_dump(exclude_unset=True))
            store.save_projekt(folder, projekt, mark_dirty_children=False)
            return s
    raise HTTPException(404, "strand not found")


@router.delete("/projects/{project_id}/strands/{strand_id}")
def delete_strand(project_id: str, strand_id: str):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    projekt["strands"] = [s for s in projekt.get("strands", []) if s["id"] != strand_id]
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return {"ok": True}


@router.put("/projects/{project_id}/strands/reorder")
def reorder_strands(project_id: str, body: ReorderIn):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    by_id = {s["id"]: s for s in projekt.get("strands", [])}
    ordered = []
    for i, sid in enumerate(body.ids):
        if sid not in by_id:
            raise HTTPException(400, f"unknown strand {sid}")
        by_id[sid]["sort"] = i
        ordered.append(by_id[sid])
    for sid, s in by_id.items():
        if sid not in body.ids:
            ordered.append(s)
    projekt["strands"] = ordered
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return ordered


@router.get("/projects/{project_id}/characters")
def list_characters(project_id: str):
    return get_store().load_projekt(folder_for(project_id)).get("characters", [])


@router.post("/projects/{project_id}/characters")
def create_character(project_id: str, body: CharacterIn):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    item = {"id": new_id("char"), **body.model_dump()}
    projekt.setdefault("characters", []).append(item)
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return item


@router.patch("/projects/{project_id}/characters/{character_id}")
def patch_character(project_id: str, character_id: str, body: CharacterPatch):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    for c in projekt.get("characters", []):
        if c["id"] == character_id:
            c.update(body.model_dump(exclude_unset=True))
            store.save_projekt(folder, projekt, mark_dirty_children=False)
            return c
    raise HTTPException(404, "character not found")


@router.delete("/projects/{project_id}/characters/{character_id}")
def delete_character(project_id: str, character_id: str):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    projekt["characters"] = [c for c in projekt.get("characters", []) if c["id"] != character_id]
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return {"ok": True}


@router.get("/projects/{project_id}/places")
def list_places(project_id: str):
    return get_store().load_projekt(folder_for(project_id)).get("places", [])


@router.post("/projects/{project_id}/places")
def create_place(project_id: str, body: PlaceIn):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    item = {"id": new_id("place"), **body.model_dump()}
    projekt.setdefault("places", []).append(item)
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return item


@router.patch("/projects/{project_id}/places/{place_id}")
def patch_place(project_id: str, place_id: str, body: PlacePatch):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    for p in projekt.get("places", []):
        if p["id"] == place_id:
            p.update(body.model_dump(exclude_unset=True))
            store.save_projekt(folder, projekt, mark_dirty_children=False)
            return p
    raise HTTPException(404, "place not found")


@router.delete("/projects/{project_id}/places/{place_id}")
def delete_place(project_id: str, place_id: str):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    projekt["places"] = [p for p in projekt.get("places", []) if p["id"] != place_id]
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return {"ok": True}


@router.get("/projects/{project_id}/canon-facts")
def list_canon(project_id: str):
    return get_store().load_projekt(folder_for(project_id)).get("canon_facts", [])


@router.post("/projects/{project_id}/canon-facts")
def create_canon(project_id: str, body: CanonFactIn):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    item = {"id": new_id("canon"), **body.model_dump()}
    projekt.setdefault("canon_facts", []).append(item)
    store.save_projekt(folder, projekt, mark_dirty_children=True)
    return item


@router.patch("/projects/{project_id}/canon-facts/{fact_id}")
def patch_canon(project_id: str, fact_id: str, body: CanonFactPatch):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    for f in projekt.get("canon_facts", []):
        if f["id"] == fact_id:
            f.update(body.model_dump(exclude_unset=True))
            store.save_projekt(folder, projekt, mark_dirty_children=True)
            return f
    raise HTTPException(404, "canon fact not found")


@router.delete("/projects/{project_id}/canon-facts/{fact_id}")
def delete_canon(project_id: str, fact_id: str):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    projekt["canon_facts"] = [f for f in projekt.get("canon_facts", []) if f["id"] != fact_id]
    store.save_projekt(folder, projekt, mark_dirty_children=False)
    return {"ok": True}


# --- arcs ---


@router.get("/projects/{project_id}/arcs")
def list_arcs(project_id: str):
    struktur = get_store().load_struktur(folder_for(project_id))
    return sorted(struktur.get("arcs", []), key=lambda a: a.get("sort", 0))


@router.post("/projects/{project_id}/arcs")
def create_arc(project_id: str, body: ArcIn):
    store = get_store()
    folder = folder_for(project_id)
    struktur = store.load_struktur(folder)
    now = utc_now()
    arc = {
        "id": new_id("arc"),
        "strand_id": body.strand_id,
        "level": 2,
        "title": body.title,
        "body": body.body,
        "sort": body.sort,
        "status": body.status,
        "document": {"version": 1, "content": body.body, "dirty": False, "updated": now},
    }
    struktur.setdefault("arcs", []).append(arc)
    store.save_struktur(folder, struktur, mark_dirty_children=False)
    return arc


@router.patch("/projects/{project_id}/arcs/{arc_id}")
def patch_arc(project_id: str, arc_id: str, body: ArcPatch):
    store = get_store()
    folder = folder_for(project_id)
    struktur = store.load_struktur(folder)
    for arc in struktur.get("arcs", []):
        if arc["id"] == arc_id:
            data = body.model_dump(exclude_unset=True)
            mark = "body" in data
            if "body" in data:
                arc["body"] = data.pop("body")
                doc = arc.setdefault("document", {})
                doc["content"] = arc["body"]
                doc["updated"] = utc_now()
                doc["version"] = int(doc.get("version") or 0) + 1
            arc.update(data)
            store.save_struktur(folder, struktur, mark_dirty_children=mark)
            return arc
    raise HTTPException(404, "arc not found")


@router.delete("/projects/{project_id}/arcs/{arc_id}")
def delete_arc(project_id: str, arc_id: str):
    store = get_store()
    folder = folder_for(project_id)
    struktur = store.load_struktur(folder)
    struktur["arcs"] = [a for a in struktur.get("arcs", []) if a["id"] != arc_id]
    store.save_struktur(folder, struktur, mark_dirty_children=False)
    return {"ok": True}


@router.put("/projects/{project_id}/arcs/reorder")
def reorder_arcs(project_id: str, body: ReorderIn):
    store = get_store()
    folder = folder_for(project_id)
    struktur = store.load_struktur(folder)
    by_id = {a["id"]: a for a in struktur.get("arcs", [])}
    ordered = []
    for i, aid in enumerate(body.ids):
        if aid not in by_id:
            raise HTTPException(400, f"unknown arc {aid}")
        by_id[aid]["sort"] = i
        ordered.append(by_id[aid])
    struktur["arcs"] = ordered
    store.save_struktur(folder, struktur, mark_dirty_children=False)
    return ordered


@router.get("/projects/{project_id}/arcs/{arc_id}/document")
def get_arc_document(project_id: str, arc_id: str):
    struktur = get_store().load_struktur(folder_for(project_id))
    for arc in struktur.get("arcs", []):
        if arc["id"] == arc_id:
            return arc.get("document") or {"content": arc.get("body", ""), "version": 1, "dirty": False}
    raise HTTPException(404, "arc not found")


@router.put("/projects/{project_id}/arcs/{arc_id}/document")
def put_arc_document(project_id: str, arc_id: str, body: DocumentPut):
    store = get_store()
    folder = folder_for(project_id)
    struktur = store.load_struktur(folder)
    for arc in struktur.get("arcs", []):
        if arc["id"] == arc_id:
            doc = arc.setdefault("document", {})
            if body.bump_version:
                doc["version"] = int(doc.get("version") or 0) + 1
                store._append_version(folder, f"{arc_id}:arc_body", doc["version"], body.content, body.author)
            doc["content"] = body.content
            arc["body"] = body.content
            doc["updated"] = utc_now()
            if body.clear_dirty:
                doc["dirty"] = False
            store.save_struktur(folder, struktur, mark_dirty_children=True)
            return doc
    raise HTTPException(404, "arc not found")


# --- chapters ---


@router.get("/projects/{project_id}/chapters")
def list_chapters(project_id: str, strand_id: Optional[str] = None, order: str = "sort"):
    store = get_store()
    folder = folder_for(project_id)
    chapters = store.list_chapters(folder)
    if strand_id:
        chapters = [c for c in chapters if c.get("strand_id") == strand_id]
    if order == "time":
        chapters.sort(
            key=lambda c: (
                c.get("time_sort") or c.get("time_label") or "",
                c.get("sort", 0),
            )
        )
    else:
        chapters.sort(key=lambda c: (c.get("sort", 0), c.get("number", 0)))
    # slim list for navigator
    return [
        {
            "id": c["id"],
            "number": c.get("number"),
            "title": c.get("title"),
            "strand_id": c.get("strand_id"),
            "arc_id": c.get("arc_id"),
            "pov_character_id": c.get("pov_character_id"),
            "time_label": c.get("time_label"),
            "time_sort": c.get("time_sort"),
            "place_id": c.get("place_id"),
            "function": c.get("function"),
            "status": c.get("status"),
            "sort": c.get("sort"),
            "dirty": any(
                (c.get("documents") or {}).get(layer, {}).get("dirty")
                for layer in ("summary", "beats", "prose", "review")
            ),
            "words": (c.get("documents") or {}).get("prose", {}).get("words", 0),
            "cliffhanger": c.get("cliffhanger"),
        }
        for c in chapters
    ]


@router.post("/projects/{project_id}/chapters")
def create_chapter(project_id: str, body: ChapterIn):
    store = get_store()
    folder = folder_for(project_id)
    existing = store.list_chapters(folder)
    number = body.number if body.number is not None else (max((c["number"] for c in existing), default=0) + 1)
    if any(c["number"] == number for c in existing):
        raise HTTPException(400, f"number {number} already used")
    sort = max((c.get("sort", 0) for c in existing), default=-1) + 1
    chapter = {
        "schema_version": 1,
        "id": new_id("ch"),
        "number": number,
        "title": body.title or f"Kapitel {number}",
        "strand_id": body.strand_id,
        "arc_id": body.arc_id,
        "pov_character_id": body.pov_character_id,
        "time_label": body.time_label,
        "time_sort": body.time_sort,
        "place_id": body.place_id,
        "function": body.function,
        "status": "empty",
        "sort": sort,
    }
    return store.save_chapter(folder, chapter)


@router.post("/projects/{project_id}/chapters/bulk")
def bulk_chapters(project_id: str, body: ChapterBulkIn):
    store = get_store()
    folder = folder_for(project_id)
    existing = store.list_chapters(folder)
    start = max((c["number"] for c in existing), default=0) + 1
    sort_start = max((c.get("sort", 0) for c in existing), default=-1) + 1
    created = []
    for i in range(body.count):
        number = start + i
        chapter = {
            "schema_version": 1,
            "id": new_id("ch"),
            "number": number,
            "title": f"{body.title_prefix} {number}",
            "strand_id": None,
            "arc_id": None,
            "pov_character_id": None,
            "time_label": "",
            "time_sort": None,
            "place_id": None,
            "function": "",
            "status": "empty",
            "sort": sort_start + i,
        }
        # write without full rebuild each time for speed
        chapter = store._ensure_chapter_docs(chapter)
        store._write_chapter_file(folder, chapter)
        created.append(chapter)
    store.rebuild_index(folder)
    return {"created": len(created), "chapters": [{"id": c["id"], "number": c["number"], "title": c["title"]} for c in created]}


@router.get("/projects/{project_id}/chapters/{chapter_id}")
def get_chapter(project_id: str, chapter_id: str):
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    return chapter


@router.patch("/projects/{project_id}/chapters/{chapter_id}")
def patch_chapter(project_id: str, chapter_id: str, body: ChapterPatch):
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    chapter.update(body.model_dump(exclude_unset=True))
    return store.save_chapter(folder, chapter)


@router.delete("/projects/{project_id}/chapters/{chapter_id}")
def delete_chapter(project_id: str, chapter_id: str):
    store = get_store()
    folder = folder_for(project_id)
    path, chapter = store.load_chapter(folder, chapter_id)
    path.unlink(missing_ok=True)
    # prose/review files
    for layer in ("prose", "review"):
        rel = (chapter.get("documents") or {}).get(layer, {}).get("file")
        if rel:
            (folder / "kapitel" / rel).unlink(missing_ok=True)
    store.rebuild_index(folder)
    return {"ok": True}


@router.put("/projects/{project_id}/chapters/reorder")
def reorder_chapters(project_id: str, body: ReorderIn):
    store = get_store()
    folder = folder_for(project_id)
    chapters = {c["id"]: c for c in store.list_chapters(folder)}
    if set(body.ids) != set(chapters.keys()):
        raise HTTPException(400, "ids must include all chapters exactly once")
    for i, cid in enumerate(body.ids):
        ch = chapters[cid]
        ch["sort"] = i
        store._write_chapter_file(folder, ch)
    store.rebuild_index(folder)
    return list_chapters(project_id)


@router.post("/projects/{project_id}/chapters/renumber")
def renumber_chapters(project_id: str):
    """Assign number = sort+1 and rename files."""
    store = get_store()
    folder = folder_for(project_id)
    chapters = store.list_chapters(folder)
    # write to temp numbers first to avoid collisions
    for i, ch in enumerate(chapters):
        ch["number"] = 10000 + i
        store._write_chapter_file(folder, ch)
    for i, ch in enumerate(chapters):
        ch["number"] = i + 1
        # update prose filenames in metadata
        docs = ch.get("documents") or {}
        if "prose" in docs:
            old = folder / "kapitel" / (docs["prose"].get("file") or "")
            new_rel = f"{ch['number']:03d}.prosa.md"
            if old.exists() and old.name != new_rel:
                old.rename(folder / "kapitel" / new_rel)
            docs["prose"]["file"] = new_rel
        if "review" in docs:
            old = folder / "kapitel" / (docs["review"].get("file") or "")
            new_rel = f"{ch['number']:03d}.lektorat.md"
            if old.exists() and old.name != new_rel:
                old.rename(folder / "kapitel" / new_rel)
            docs["review"]["file"] = new_rel
        store._write_chapter_file(folder, ch)
    store.rebuild_index(folder)
    return list_chapters(project_id)


@router.get("/projects/{project_id}/chapters/{chapter_id}/documents/{layer}")
def get_document(project_id: str, chapter_id: str, layer: str):
    if layer not in ("summary", "beats", "prose", "review"):
        raise HTTPException(400, "invalid layer")
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    docs = chapter.get("documents") or {}
    if layer == "prose":
        content = store.read_prose(folder, chapter)
        meta = docs.get("prose", {})
        return {**meta, "content": content}
    if layer == "review":
        meta = docs.get("review", {})
        rel = meta.get("file")
        content = ""
        if rel and (folder / "kapitel" / rel).exists():
            from app.persistence.store import strip_frontmatter

            content = strip_frontmatter((folder / "kapitel" / rel).read_text(encoding="utf-8"))
        return {**meta, "content": content}
    return docs.get(layer) or {"content": "", "version": 0, "dirty": False}


@router.put("/projects/{project_id}/chapters/{chapter_id}/documents/{layer}")
def put_document(project_id: str, chapter_id: str, layer: str, body: DocumentPut):
    if layer not in ("summary", "beats", "prose", "review"):
        raise HTTPException(400, "invalid layer")
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    chapter = store.write_layer_content(
        folder,
        chapter,
        layer,
        body.content,
        author=body.author,
        bump_version=body.bump_version,
    )
    if body.clear_dirty:
        chapter["documents"][layer]["dirty"] = False
        store._write_chapter_file(folder, chapter)
        store.rebuild_index(folder)
    return get_document(project_id, chapter_id, layer)


@router.get("/projects/{project_id}/chapters/{chapter_id}/documents/{layer}/versions")
def list_document_versions(project_id: str, chapter_id: str, layer: str):
    store = get_store()
    folder = folder_for(project_id)
    return store.list_versions(folder, f"{chapter_id}:{layer}")


@router.post("/projects/{project_id}/chapters/{chapter_id}/dirty/clear")
def clear_chapter_dirty(project_id: str, chapter_id: str):
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    for layer in ("summary", "beats", "prose", "review"):
        if layer in chapter.get("documents", {}):
            chapter["documents"][layer]["dirty"] = False
    store._write_chapter_file(folder, chapter)
    store.rebuild_index(folder)
    return {"ok": True}


@router.get("/projects/{project_id}/chapters/{chapter_id}/cliffhanger")
def get_cliffhanger(project_id: str, chapter_id: str):
    _, chapter = get_store().load_chapter(folder_for(project_id), chapter_id)
    return chapter.get("cliffhanger") or {"text": "", "type": "", "strength": 0}


@router.put("/projects/{project_id}/chapters/{chapter_id}/cliffhanger")
def put_cliffhanger(project_id: str, chapter_id: str, body: CliffhangerIn):
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    chapter["cliffhanger"] = body.model_dump()
    store.save_chapter(folder, chapter)
    return chapter["cliffhanger"]


# --- questions ---


@router.get("/projects/{project_id}/questions")
def list_questions(project_id: str):
    return get_store().load_fragen(folder_for(project_id)).get("questions", [])


@router.post("/projects/{project_id}/questions")
def create_question(project_id: str, body: QuestionIn):
    store = get_store()
    folder = folder_for(project_id)
    fragen = store.load_fragen(folder)
    q = {
        "id": new_id("q"),
        **body.model_dump(),
        "status": "offen",
        "opened_chapter_id": None,
        "closed_chapter_id": None,
        "events": [],
    }
    fragen.setdefault("questions", []).append(q)
    store.save_fragen(folder, fragen)
    return q


@router.patch("/projects/{project_id}/questions/{question_id}")
def patch_question(project_id: str, question_id: str, body: QuestionPatch):
    store = get_store()
    folder = folder_for(project_id)
    fragen = store.load_fragen(folder)
    for q in fragen.get("questions", []):
        if q["id"] == question_id:
            q.update(body.model_dump(exclude_unset=True))
            store.save_fragen(folder, fragen)
            return q
    raise HTTPException(404, "question not found")


@router.delete("/projects/{project_id}/questions/{question_id}")
def delete_question(project_id: str, question_id: str):
    store = get_store()
    folder = folder_for(project_id)
    fragen = store.load_fragen(folder)
    fragen["questions"] = [q for q in fragen.get("questions", []) if q["id"] != question_id]
    # clean chapter refs
    for chapter in store.list_chapters(folder):
        refs = chapter.get("question_event_refs") or []
        new_refs = [r for r in refs if r.get("question_id") != question_id]
        if len(new_refs) != len(refs):
            chapter["question_event_refs"] = new_refs
            store._write_chapter_file(folder, chapter)
    store.save_fragen(folder, fragen)
    return {"ok": True}


@router.post("/projects/{project_id}/questions/{question_id}/events")
def add_question_event(project_id: str, question_id: str, body: QuestionEventIn):
    store = get_store()
    folder = folder_for(project_id)
    fragen = store.load_fragen(folder)
    for q in fragen.get("questions", []):
        if q["id"] == question_id:
            ev = {"id": new_id("qe"), **body.model_dump()}
            q.setdefault("events", []).append(ev)
            store.save_fragen(folder, fragen)
            _, chapter = store.load_chapter(folder, body.chapter_id)
            refs = chapter.setdefault("question_event_refs", [])
            refs.append({"question_id": question_id, "event_id": ev["id"]})
            store._write_chapter_file(folder, chapter)
            store.rebuild_index(folder)
            return ev
    raise HTTPException(404, "question not found")


@router.delete("/projects/{project_id}/questions/{question_id}/events/{event_id}")
def delete_question_event(project_id: str, question_id: str, event_id: str):
    store = get_store()
    folder = folder_for(project_id)
    fragen = store.load_fragen(folder)
    for q in fragen.get("questions", []):
        if q["id"] == question_id:
            before = q.get("events", [])
            q["events"] = [e for e in before if e["id"] != event_id]
            store.save_fragen(folder, fragen)
            for chapter in store.list_chapters(folder):
                refs = chapter.get("question_event_refs") or []
                new_refs = [r for r in refs if r.get("event_id") != event_id]
                if len(new_refs) != len(refs):
                    chapter["question_event_refs"] = new_refs
                    store._write_chapter_file(folder, chapter)
            store.rebuild_index(folder)
            return {"ok": True}
    raise HTTPException(404, "question not found")


# --- character beats ---


@router.get("/projects/{project_id}/chapters/{chapter_id}/character-beats")
def list_beats(project_id: str, chapter_id: str):
    _, chapter = get_store().load_chapter(folder_for(project_id), chapter_id)
    return chapter.get("character_beats", [])


@router.post("/projects/{project_id}/chapters/{chapter_id}/character-beats")
def create_beat(project_id: str, chapter_id: str, body: CharacterBeatIn):
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    beat = {
        "id": new_id("cb"),
        "character_id": body.character_id,
        "arc_position": body.arc_position,
        "change": body.change,
        "emotional_state": body.emotional_state,
        "decision": body.decision,
        "cost": body.cost,
        "notes": body.notes,
        "learns": [{"id": new_id("ke"), **k.model_dump()} for k in body.learns],
        "relationships": [{"id": new_id("rb"), **r.model_dump()} for r in body.relationships],
    }
    chapter.setdefault("character_beats", []).append(beat)
    store.save_chapter(folder, chapter)
    return beat


@router.put("/projects/{project_id}/chapters/{chapter_id}/character-beats/{beat_id}")
def replace_beat(project_id: str, chapter_id: str, beat_id: str, body: CharacterBeatIn):
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    for i, beat in enumerate(chapter.get("character_beats", [])):
        if beat["id"] == beat_id:
            chapter["character_beats"][i] = {
                "id": beat_id,
                "character_id": body.character_id,
                "arc_position": body.arc_position,
                "change": body.change,
                "emotional_state": body.emotional_state,
                "decision": body.decision,
                "cost": body.cost,
                "notes": body.notes,
                "learns": [{"id": new_id("ke"), **k.model_dump()} for k in body.learns],
                "relationships": [{"id": new_id("rb"), **r.model_dump()} for r in body.relationships],
            }
            store.save_chapter(folder, chapter)
            return chapter["character_beats"][i]
    raise HTTPException(404, "beat not found")


@router.delete("/projects/{project_id}/chapters/{chapter_id}/character-beats/{beat_id}")
def delete_beat(project_id: str, chapter_id: str, beat_id: str):
    store = get_store()
    folder = folder_for(project_id)
    _, chapter = store.load_chapter(folder, chapter_id)
    chapter["character_beats"] = [b for b in chapter.get("character_beats", []) if b["id"] != beat_id]
    store.save_chapter(folder, chapter)
    return {"ok": True}


# --- analytics ---


@router.get("/projects/{project_id}/analytics/questions/open-at/{chapter_id}")
def analytics_open_at(project_id: str, chapter_id: str):
    store = get_store()
    folder = folder_for(project_id)
    return open_questions_at(store.load_fragen(folder), store.list_chapters(folder), chapter_id)


@router.get("/projects/{project_id}/analytics/questions/curve")
def analytics_curve(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    return tension_curve(store.load_fragen(folder), store.list_chapters(folder))


@router.get("/projects/{project_id}/analytics/questions/matrix")
def analytics_matrix(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    return question_matrix(store.load_fragen(folder), store.list_chapters(folder))


@router.get("/projects/{project_id}/analytics/questions/checklist")
def analytics_checklist(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    return unanswered_checklist(store.load_fragen(folder))


@router.get("/projects/{project_id}/analytics/knowledge/{character_id}")
def analytics_knowledge(project_id: str, character_id: str, as_of_chapter_id: str = Query(...)):
    store = get_store()
    folder = folder_for(project_id)
    return {
        "character_id": character_id,
        "as_of_chapter_id": as_of_chapter_id,
        "knows": knowledge_at(store.list_chapters(folder), character_id, as_of_chapter_id),
    }


@router.get("/projects/{project_id}/analytics/relationships/{a}/{b}")
def analytics_relationships(project_id: str, a: str, b: str):
    store = get_store()
    folder = folder_for(project_id)
    return relationship_timeline(store.list_chapters(folder), a, b)


@router.get("/projects/{project_id}/analytics/wordcounts")
def analytics_wordcounts(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    chapters = store.list_chapters(folder)
    prose = {c["id"]: store.read_prose(folder, c) for c in chapters}
    projekt = store.load_projekt(folder)
    wc = project_wordcounts(chapters, prose)
    wc["target"] = projekt.get("target_wordcount", 0)
    return wc


# --- export / import ---


@router.post("/projects/{project_id}/export/json")
def export_json(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    return store.export_full_json(folder)


@router.post("/projects/import/json")
def import_json(payload: dict[str, Any]):
    store = get_store()
    projekt = store.import_full_json(payload)
    return projekt


@router.post("/projects/{project_id}/export/markdown")
def export_markdown(project_id: str):
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    chapters = store.list_chapters(folder)
    parts = [f"# {projekt['title']}", "", projekt.get("premise") or "", ""]
    for ch in chapters:
        parts.append(f"## {ch.get('number')}. {ch.get('title')}")
        parts.append("")
        parts.append(store.read_prose(folder, ch))
        parts.append("")
    return {"filename": f"{folder.name}.md", "content": "\n".join(parts)}


@router.post("/projects/{project_id}/export/docx")
def export_docx(project_id: str):
    from docx import Document
    from io import BytesIO
    import base64

    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    chapters = store.list_chapters(folder)
    doc = Document()
    doc.add_heading(projekt["title"], 0)
    if projekt.get("premise"):
        doc.add_paragraph(projekt["premise"])
    for ch in chapters:
        doc.add_heading(f"{ch.get('number')}. {ch.get('title')}", level=1)
        prose = store.read_prose(folder, ch)
        for para in prose.split("\n\n"):
            if para.strip():
                doc.add_paragraph(para.strip())
    buf = BytesIO()
    doc.save(buf)
    return {
        "filename": f"{folder.name}.docx",
        "content_base64": base64.b64encode(buf.getvalue()).decode("ascii"),
    }


@router.post("/projects/import/markdown")
def import_markdown(chapters: list[dict[str, Any]], title: str = "Importiertes Manuskript"):
    """Import from a list of {number, title, prose_md, summary?}."""
    store = get_store()
    projekt = store.create_project(title)
    folder = store.project_path(projekt["id"])
    for item in chapters:
        number = int(item["number"])
        chapter = {
            "schema_version": 1,
            "id": new_id("ch"),
            "number": number,
            "title": item.get("title") or f"Kapitel {number}",
            "strand_id": None,
            "arc_id": None,
            "pov_character_id": None,
            "time_label": "",
            "time_sort": None,
            "place_id": None,
            "function": "",
            "status": "empty",
            "sort": number - 1,
        }
        chapter = store._ensure_chapter_docs(chapter)
        summary = item.get("summary") or ""
        if summary:
            chapter["documents"]["summary"]["content"] = summary
            chapter["documents"]["summary"]["version"] = 1
        store._write_chapter_file(folder, chapter)
        if item.get("prose_md"):
            store.write_prose(folder, chapter, item["prose_md"], bump_version=True)
    store.rebuild_index(folder)
    return store.load_projekt(folder)

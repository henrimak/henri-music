from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Optional

from sqlmodel import Session, select

from app.db import dispose_engine, get_engine, get_session
from app.models import (
    ArcRow,
    CanonFactRow,
    ChapterRow,
    CharacterBeatRow,
    CharacterRow,
    CliffhangerRow,
    DocumentRow,
    DocumentVersionRow,
    KnowledgeEventRow,
    PlaceRow,
    ProjectRow,
    QuestionEventRow,
    QuestionRow,
    RelationshipBeatRow,
    SettingRow,
    SettingRubricRow,
    StrandRow,
)
from app.persistence.io import (
    DEFAULT_RUBRICS,
    DEFAULT_SETTINGS,
    SCHEMA_VERSION,
    STATUS_FROM_EVENT,
    atomic_write_json,
    atomic_write_text,
    chapter_filename,
    new_id,
    normalize_json,
    read_json,
    sha256_text,
    slugify,
    utc_now,
    word_count,
)
from app.persistence.migrate import migrate_document


class ProjectStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def list_project_dirs(self) -> list[Path]:
        return sorted(
            p for p in self.data_dir.iterdir() if p.is_dir() and (p / "projekt.json").exists()
        )

    def project_path(self, project_id: str) -> Path:
        for p in self.list_project_dirs():
            meta = read_json(p / "meta.json") if (p / "meta.json").exists() else {}
            proj = read_json(p / "projekt.json")
            if proj.get("id") == project_id or meta.get("project_id") == project_id:
                return p
        raise FileNotFoundError(f"Project {project_id} not found")

    def sqlite_path(self, folder: Path) -> Path:
        return folder / "index.sqlite"

    def session_for(self, folder: Path) -> Session:
        return get_session(str(self.sqlite_path(folder)))

    def create_project(self, title: str, slug: Optional[str] = None) -> dict[str, Any]:
        base = slugify(slug or title)
        folder = self.data_dir / base
        n = 2
        while folder.exists():
            folder = self.data_dir / f"{base}-{n}"
            n += 1
        folder.mkdir(parents=True)
        (folder / "kapitel").mkdir()
        (folder / "versionen").mkdir()
        (folder / "export").mkdir()
        (folder / "logs").mkdir()

        now = utc_now()
        project_id = new_id("proj")
        projekt = {
            "schema_version": SCHEMA_VERSION,
            "id": project_id,
            "title": title,
            "premise": "",
            "genre": "",
            "audience": "",
            "logline": "",
            "themes": [],
            "style_sample": "",
            "target_wordcount": 90000,
            "pov_default": None,
            "tense": "past",
            "created": now,
            "updated": now,
            "settings": [{"key": k, "value_int": 5, "value_text": None} for k in DEFAULT_SETTINGS],
            "setting_rubrics": [
                {"key": k, "bands": DEFAULT_RUBRICS.get(k, [])} for k in DEFAULT_SETTINGS
            ],
            "strands": [],
            "characters": [],
            "places": [],
            "canon_facts": [],
        }
        struktur = {"schema_version": SCHEMA_VERSION, "project_id": project_id, "arcs": []}
        fragen = {"schema_version": SCHEMA_VERSION, "project_id": project_id, "questions": []}
        meta = {
            "schema_version": SCHEMA_VERSION,
            "project_id": project_id,
            "slug": folder.name,
            "created": now,
            "updated": now,
        }
        atomic_write_json(folder / "meta.json", meta)
        atomic_write_json(folder / "projekt.json", projekt)
        atomic_write_json(folder / "struktur.json", struktur)
        atomic_write_json(folder / "fragen.json", fragen)
        self.rebuild_index(folder)
        return projekt

    def delete_project(self, project_id: str) -> None:
        folder = self.project_path(project_id)
        dispose_engine(str(self.sqlite_path(folder)))
        shutil.rmtree(folder)

    def load_projekt(self, folder: Path) -> dict[str, Any]:
        return migrate_document(read_json(folder / "projekt.json"))

    def load_struktur(self, folder: Path) -> dict[str, Any]:
        return migrate_document(read_json(folder / "struktur.json"))

    def load_fragen(self, folder: Path) -> dict[str, Any]:
        return migrate_document(read_json(folder / "fragen.json"))

    def load_chapter(self, folder: Path, chapter_id: str) -> tuple[Path, dict[str, Any]]:
        for path in sorted((folder / "kapitel").glob("*.json")):
            doc = migrate_document(read_json(path))
            if doc.get("id") == chapter_id:
                return path, doc
        raise FileNotFoundError(f"Chapter {chapter_id} not found")

    def list_chapters(self, folder: Path) -> list[dict[str, Any]]:
        chapters = []
        for path in sorted((folder / "kapitel").glob("*.json")):
            chapters.append(migrate_document(read_json(path)))
        chapters.sort(key=lambda c: (c.get("sort", 0), c.get("number", 0)))
        return chapters

    def save_projekt(self, folder: Path, projekt: dict[str, Any], *, mark_dirty_children: bool = True) -> dict[str, Any]:
        projekt = migrate_document(projekt)
        projekt["updated"] = utc_now()
        atomic_write_json(folder / "projekt.json", projekt)
        if mark_dirty_children:
            self._mark_all_chapter_docs_dirty(folder)
            struktur = self.load_struktur(folder)
            for arc in struktur.get("arcs", []):
                doc = arc.setdefault("document", {})
                doc["dirty"] = True
            self.save_struktur(folder, struktur, mark_dirty_children=False)
        self._sync_meta(folder)
        self.rebuild_index(folder)
        return projekt

    def save_struktur(self, folder: Path, struktur: dict[str, Any], *, mark_dirty_children: bool = True) -> dict[str, Any]:
        struktur = migrate_document(struktur)
        # keep body alias in sync with document.content
        for arc in struktur.get("arcs", []):
            doc = arc.setdefault(
                "document",
                {"version": 1, "content": arc.get("body", ""), "dirty": False, "updated": utc_now()},
            )
            if "content" in doc:
                arc["body"] = doc["content"]
            else:
                doc["content"] = arc.get("body", "")
        atomic_write_json(folder / "struktur.json", struktur)
        if mark_dirty_children:
            for chapter in self.list_chapters(folder):
                arc_id = chapter.get("arc_id")
                if not arc_id:
                    continue
                docs = chapter.setdefault("documents", {})
                for layer in ("summary", "beats", "prose"):
                    if layer in docs:
                        docs[layer]["dirty"] = True
                self._write_chapter_file(folder, chapter)
        self._sync_meta(folder)
        self.rebuild_index(folder)
        return struktur

    def save_fragen(self, folder: Path, fragen: dict[str, Any]) -> dict[str, Any]:
        fragen = migrate_document(fragen)
        # derive status from last event
        for q in fragen.get("questions", []):
            events = sorted(q.get("events", []), key=lambda e: e.get("sort", 0))
            if events:
                last = events[-1]
                q["status"] = STATUS_FROM_EVENT.get(last["kind"], q.get("status", "offen"))
                if last["kind"] == "gestellt" and not q.get("opened_chapter_id"):
                    q["opened_chapter_id"] = last.get("chapter_id")
                if last["kind"] in ("beantwortet", "fallengelassen"):
                    q["closed_chapter_id"] = last.get("chapter_id")
        atomic_write_json(folder / "fragen.json", fragen)
        self._sync_meta(folder)
        self.rebuild_index(folder)
        return fragen

    def save_chapter(self, folder: Path, chapter: dict[str, Any], *, dirty_from: Optional[str] = None) -> dict[str, Any]:
        chapter = migrate_document(chapter)
        chapter = self._ensure_chapter_docs(chapter)
        if dirty_from == "summary":
            for layer in ("beats", "prose"):
                chapter["documents"][layer]["dirty"] = True
        elif dirty_from == "beats":
            chapter["documents"]["prose"]["dirty"] = True
        chapter["status"] = derive_chapter_status(chapter, folder)
        self._write_chapter_file(folder, chapter)
        self._sync_meta(folder)
        self.rebuild_index(folder)
        return chapter

    def _write_chapter_file(self, folder: Path, chapter: dict[str, Any]) -> Path:
        # remove old file if number/filename changed
        kap = folder / "kapitel"
        for path in kap.glob("*.json"):
            try:
                existing = read_json(path)
            except Exception:
                continue
            if existing.get("id") == chapter["id"] and path.name != chapter_filename(chapter["number"]):
                path.unlink(missing_ok=True)
        path = kap / chapter_filename(int(chapter["number"]))
        atomic_write_json(path, chapter)
        return path

    def _ensure_chapter_docs(self, chapter: dict[str, Any]) -> dict[str, Any]:
        now = utc_now()
        docs = chapter.setdefault("documents", {})
        for layer in ("summary", "beats"):
            docs.setdefault(
                layer,
                {"version": 0, "content": "", "dirty": False, "updated": now, "model_used": None},
            )
        num = int(chapter["number"])
        docs.setdefault(
            "prose",
            {
                "version": 0,
                "file": f"{num:03d}.prosa.md",
                "sha256": None,
                "words": 0,
                "dirty": False,
                "updated": None,
                "model_used": None,
            },
        )
        docs.setdefault(
            "review",
            {
                "version": 0,
                "file": f"{num:03d}.lektorat.md",
                "sha256": None,
                "dirty": False,
                "updated": None,
                "model_used": None,
            },
        )
        chapter.setdefault(
            "cliffhanger",
            {"text": "", "type": "", "strength": 0},
        )
        chapter.setdefault("question_event_refs", [])
        chapter.setdefault("character_beats", [])
        chapter.setdefault("time_sort", None)
        return chapter

    def read_prose(self, folder: Path, chapter: dict[str, Any]) -> str:
        rel = chapter.get("documents", {}).get("prose", {}).get("file")
        if not rel:
            return ""
        path = folder / "kapitel" / rel
        if not path.exists():
            return ""
        text = path.read_text(encoding="utf-8")
        return strip_frontmatter(text)

    def write_prose(
        self,
        folder: Path,
        chapter: dict[str, Any],
        content: str,
        *,
        author: str = "human",
        bump_version: bool = True,
    ) -> dict[str, Any]:
        chapter = self._ensure_chapter_docs(chapter)
        num = int(chapter["number"])
        rel = f"{num:03d}.prosa.md"
        prose_meta = chapter["documents"]["prose"]
        if bump_version:
            prose_meta["version"] = int(prose_meta.get("version") or 0) + 1
            self._append_version(folder, f"{chapter['id']}:prose", prose_meta["version"], content, author)
        body = render_frontmatter(
            {
                "schema_version": SCHEMA_VERSION,
                "chapter_id": chapter["id"],
                "layer": "prose",
                "version": prose_meta["version"],
                "author": author,
                "updated": utc_now(),
            },
            content,
        )
        path = folder / "kapitel" / rel
        atomic_write_text(path, body)
        prose_meta["file"] = rel
        prose_meta["sha256"] = sha256_text(content)
        prose_meta["words"] = word_count(content)
        prose_meta["updated"] = utc_now()
        prose_meta["model_used"] = author if author.startswith("model:") else None
        chapter["status"] = derive_chapter_status(chapter, folder)
        self._write_chapter_file(folder, chapter)
        self._sync_meta(folder)
        self.rebuild_index(folder)
        return chapter

    def write_layer_content(
        self,
        folder: Path,
        chapter: dict[str, Any],
        layer: str,
        content: str,
        *,
        author: str = "human",
        bump_version: bool = True,
    ) -> dict[str, Any]:
        if layer == "prose":
            return self.write_prose(folder, chapter, content, author=author, bump_version=bump_version)
        if layer == "review":
            return self.write_review(folder, chapter, content, author=author, bump_version=bump_version)
        chapter = self._ensure_chapter_docs(chapter)
        meta = chapter["documents"][layer]
        if bump_version:
            meta["version"] = int(meta.get("version") or 0) + 1
            self._append_version(folder, f"{chapter['id']}:{layer}", meta["version"], content, author)
        meta["content"] = content
        meta["updated"] = utc_now()
        meta["model_used"] = author if author.startswith("model:") else None
        dirty_from = layer if layer in ("summary", "beats") else None
        return self.save_chapter(folder, chapter, dirty_from=dirty_from)

    def write_review(
        self,
        folder: Path,
        chapter: dict[str, Any],
        content: str,
        *,
        author: str = "human",
        bump_version: bool = True,
    ) -> dict[str, Any]:
        chapter = self._ensure_chapter_docs(chapter)
        num = int(chapter["number"])
        rel = f"{num:03d}.lektorat.md"
        meta = chapter["documents"]["review"]
        if bump_version:
            meta["version"] = int(meta.get("version") or 0) + 1
            self._append_version(folder, f"{chapter['id']}:review", meta["version"], content, author)
        body = render_frontmatter(
            {
                "schema_version": SCHEMA_VERSION,
                "chapter_id": chapter["id"],
                "layer": "review",
                "version": meta["version"],
                "author": author,
                "updated": utc_now(),
            },
            content,
        )
        atomic_write_text(folder / "kapitel" / rel, body)
        meta["file"] = rel
        meta["sha256"] = sha256_text(content)
        meta["updated"] = utc_now()
        chapter["status"] = derive_chapter_status(chapter, folder)
        self._write_chapter_file(folder, chapter)
        self._sync_meta(folder)
        self.rebuild_index(folder)
        return chapter

    def _append_version(self, folder: Path, document_id: str, version: int, content: str, author: str) -> None:
        vdir = folder / "versionen" / document_id.replace(":", "_")
        vdir.mkdir(parents=True, exist_ok=True)
        payload = render_frontmatter(
            {
                "schema_version": SCHEMA_VERSION,
                "document_id": document_id,
                "version": version,
                "author": author,
                "created": utc_now(),
            },
            content,
        )
        atomic_write_text(vdir / f"v{version:04d}.md", payload)

    def list_versions(self, folder: Path, document_id: str) -> list[dict[str, Any]]:
        vdir = folder / "versionen" / document_id.replace(":", "_")
        if not vdir.exists():
            return []
        out = []
        for path in sorted(vdir.glob("v*.md")):
            text = path.read_text(encoding="utf-8")
            fm, body = parse_frontmatter(text)
            out.append(
                {
                    "document_id": document_id,
                    "version": int(fm.get("version", 0)),
                    "author": fm.get("author", "human"),
                    "created": fm.get("created"),
                    "content_md": body,
                }
            )
        return out

    def _mark_all_chapter_docs_dirty(self, folder: Path) -> None:
        for chapter in self.list_chapters(folder):
            docs = chapter.setdefault("documents", {})
            for layer in ("summary", "beats", "prose"):
                if layer in docs:
                    docs[layer]["dirty"] = True
            self._write_chapter_file(folder, chapter)

    def _sync_meta(self, folder: Path) -> None:
        meta_path = folder / "meta.json"
        meta = read_json(meta_path) if meta_path.exists() else {}
        meta["schema_version"] = SCHEMA_VERSION
        meta["updated"] = utc_now()
        if "project_id" not in meta:
            meta["project_id"] = self.load_projekt(folder)["id"]
        meta["slug"] = folder.name
        atomic_write_json(meta_path, meta)

    def rebuild_index(self, folder: Path) -> None:
        import app.models  # noqa: F401 ensure tables registered

        sqlite = self.sqlite_path(folder)
        dispose_engine(str(sqlite))
        if sqlite.exists():
            sqlite.unlink()
        for suffix in ("-wal", "-shm"):
            p = Path(str(sqlite) + suffix)
            if p.exists():
                p.unlink()

        engine = get_engine(str(sqlite))
        with Session(engine) as session:
            projekt = self.load_projekt(folder)
            struktur = self.load_struktur(folder)
            fragen = self.load_fragen(folder)
            chapters = self.list_chapters(folder)

            session.add(
                ProjectRow(
                    id=projekt["id"],
                    title=projekt.get("title", ""),
                    premise=projekt.get("premise", ""),
                    genre=projekt.get("genre", ""),
                    audience=projekt.get("audience", ""),
                    logline=projekt.get("logline", ""),
                    themes_json=json.dumps(projekt.get("themes", []), ensure_ascii=False),
                    style_sample=projekt.get("style_sample", ""),
                    target_wordcount=int(projekt.get("target_wordcount") or 0),
                    pov_default=projekt.get("pov_default"),
                    tense=projekt.get("tense", "past"),
                    folder_path=str(folder),
                    created=projekt.get("created", utc_now()),
                    updated=projekt.get("updated", utc_now()),
                )
            )
            for s in projekt.get("settings", []):
                session.add(
                    SettingRow(
                        project_id=projekt["id"],
                        key=s["key"],
                        value_int=s.get("value_int"),
                        value_text=s.get("value_text"),
                    )
                )
            for r in projekt.get("setting_rubrics", []):
                session.add(
                    SettingRubricRow(
                        project_id=projekt["id"],
                        key=r["key"],
                        bands_json=json.dumps(r.get("bands", []), ensure_ascii=False),
                    )
                )
            for st in projekt.get("strands", []):
                session.add(
                    StrandRow(
                        id=st["id"],
                        project_id=projekt["id"],
                        name=st.get("name", ""),
                        color=st.get("color", "#4a6fa5"),
                        pov_character_id=st.get("pov_character_id"),
                        description=st.get("description", ""),
                        sort=int(st.get("sort", 0)),
                    )
                )
            for ch in projekt.get("characters", []):
                session.add(
                    CharacterRow(
                        id=ch["id"],
                        project_id=projekt["id"],
                        name=ch.get("name", ""),
                        role=ch.get("role", ""),
                        age=ch.get("age"),
                        voice=ch.get("voice", ""),
                        goal=ch.get("goal", ""),
                        secret=ch.get("secret", ""),
                        arc=ch.get("arc", ""),
                        notes=ch.get("notes", ""),
                    )
                )
            for pl in projekt.get("places", []):
                session.add(
                    PlaceRow(
                        id=pl["id"],
                        project_id=projekt["id"],
                        name=pl.get("name", ""),
                        description=pl.get("description", ""),
                    )
                )
            for cf in projekt.get("canon_facts", []):
                session.add(
                    CanonFactRow(
                        id=cf["id"],
                        project_id=projekt["id"],
                        key=cf.get("key", ""),
                        value=cf.get("value", ""),
                        unit=cf.get("unit"),
                        scope=cf.get("scope"),
                        locked=bool(cf.get("locked", False)),
                        source_chapter_id=cf.get("source_chapter_id"),
                    )
                )

            for arc in struktur.get("arcs", []):
                doc = arc.get("document") or {}
                content = doc.get("content", arc.get("body", ""))
                session.add(
                    ArcRow(
                        id=arc["id"],
                        project_id=projekt["id"],
                        strand_id=arc.get("strand_id"),
                        level=int(arc.get("level", 2)),
                        title=arc.get("title", ""),
                        body=content,
                        sort=int(arc.get("sort", 0)),
                        status=arc.get("status", "draft"),
                    )
                )
                session.add(
                    DocumentRow(
                        id=f"{arc['id']}:arc_body",
                        project_id=projekt["id"],
                        chapter_id=None,
                        arc_id=arc["id"],
                        owner_kind="arc",
                        layer="arc_body",
                        content_md=content,
                        version=int(doc.get("version") or 1),
                        dirty=bool(doc.get("dirty", False)),
                        updated=doc.get("updated"),
                    )
                )

            for chapter in chapters:
                chapter = self._ensure_chapter_docs(chapter)
                session.add(
                    ChapterRow(
                        id=chapter["id"],
                        project_id=projekt["id"],
                        strand_id=chapter.get("strand_id"),
                        arc_id=chapter.get("arc_id"),
                        number=int(chapter["number"]),
                        title=chapter.get("title", ""),
                        pov_character_id=chapter.get("pov_character_id"),
                        time_label=chapter.get("time_label", ""),
                        time_sort=chapter.get("time_sort"),
                        place_id=chapter.get("place_id"),
                        function=chapter.get("function", ""),
                        status=chapter.get("status", "empty"),
                        sort=int(chapter.get("sort", chapter.get("number", 0))),
                    )
                )
                cliff = chapter.get("cliffhanger") or {}
                session.add(
                    CliffhangerRow(
                        chapter_id=chapter["id"],
                        text=cliff.get("text", ""),
                        type=cliff.get("type", ""),
                        strength=int(cliff.get("strength") or 0),
                    )
                )
                docs = chapter.get("documents", {})
                for layer in ("summary", "beats"):
                    d = docs.get(layer) or {}
                    session.add(
                        DocumentRow(
                            id=f"{chapter['id']}:{layer}",
                            project_id=projekt["id"],
                            chapter_id=chapter["id"],
                            arc_id=None,
                            owner_kind="chapter",
                            layer=layer,
                            content_md=d.get("content", ""),
                            version=int(d.get("version") or 0),
                            dirty=bool(d.get("dirty", False)),
                            updated=d.get("updated"),
                            model_used=d.get("model_used"),
                            words=word_count(d.get("content", "")),
                        )
                    )
                prose = docs.get("prose") or {}
                prose_content = self.read_prose(folder, chapter)
                session.add(
                    DocumentRow(
                        id=f"{chapter['id']}:prose",
                        project_id=projekt["id"],
                        chapter_id=chapter["id"],
                        owner_kind="chapter",
                        layer="prose",
                        content_md=prose_content,
                        file_relpath=prose.get("file"),
                        sha256=prose.get("sha256"),
                        words=int(prose.get("words") or word_count(prose_content)),
                        version=int(prose.get("version") or 0),
                        dirty=bool(prose.get("dirty", False)),
                        updated=prose.get("updated"),
                        model_used=prose.get("model_used"),
                    )
                )
                review = docs.get("review") or {}
                review_path = folder / "kapitel" / (review.get("file") or f"{int(chapter['number']):03d}.lektorat.md")
                review_content = strip_frontmatter(review_path.read_text(encoding="utf-8")) if review_path.exists() else ""
                session.add(
                    DocumentRow(
                        id=f"{chapter['id']}:review",
                        project_id=projekt["id"],
                        chapter_id=chapter["id"],
                        owner_kind="chapter",
                        layer="review",
                        content_md=review_content,
                        file_relpath=review.get("file"),
                        sha256=review.get("sha256"),
                        words=word_count(review_content),
                        version=int(review.get("version") or 0),
                        dirty=bool(review.get("dirty", False)),
                        updated=review.get("updated"),
                        model_used=review.get("model_used"),
                    )
                )
                for beat in chapter.get("character_beats", []):
                    session.add(
                        CharacterBeatRow(
                            id=beat["id"],
                            chapter_id=chapter["id"],
                            character_id=beat["character_id"],
                            arc_position=beat.get("arc_position", ""),
                            change=beat.get("change", ""),
                            emotional_state=beat.get("emotional_state", ""),
                            decision=beat.get("decision", ""),
                            cost=beat.get("cost", ""),
                            notes=beat.get("notes", ""),
                        )
                    )
                    for ke in beat.get("learns", []):
                        session.add(
                            KnowledgeEventRow(
                                id=ke["id"],
                                chapter_id=chapter["id"],
                                character_id=beat["character_id"],
                                fact=ke.get("fact", ""),
                                source=ke.get("source", ""),
                                certainty=ke.get("certainty", "weiss"),
                            )
                        )
                    for rb in beat.get("relationships", []):
                        session.add(
                            RelationshipBeatRow(
                                id=rb["id"],
                                chapter_id=chapter["id"],
                                character_a_id=beat["character_id"],
                                character_b_id=rb["character_b_id"],
                                change=rb.get("change", ""),
                                new_state=rb.get("new_state", ""),
                            )
                        )

            for q in fragen.get("questions", []):
                session.add(
                    QuestionRow(
                        id=q["id"],
                        project_id=projekt["id"],
                        label=q.get("label", ""),
                        type=q.get("type", "Raetsel"),
                        strand_id=q.get("strand_id"),
                        importance=int(q.get("importance") or 1),
                        status=q.get("status", "offen"),
                        opened_chapter_id=q.get("opened_chapter_id"),
                        closed_chapter_id=q.get("closed_chapter_id"),
                        planned_close_arc_id=q.get("planned_close_arc_id"),
                        notes=q.get("notes", ""),
                    )
                )
                for ev in q.get("events", []):
                    session.add(
                        QuestionEventRow(
                            id=ev["id"],
                            question_id=q["id"],
                            chapter_id=ev["chapter_id"],
                            kind=ev["kind"],
                            note=ev.get("note", ""),
                            sort=int(ev.get("sort", 0)),
                        )
                    )

            # versions from disk
            vroot = folder / "versionen"
            if vroot.exists():
                for vdir in vroot.iterdir():
                    if not vdir.is_dir():
                        continue
                    document_id = vdir.name.replace("_", ":", 1)
                    for path in sorted(vdir.glob("v*.md")):
                        text = path.read_text(encoding="utf-8")
                        fm, body = parse_frontmatter(text)
                        session.add(
                            DocumentVersionRow(
                                id=new_id("dv"),
                                document_id=fm.get("document_id", document_id),
                                version=int(fm.get("version") or 0),
                                content_md=body,
                                author=fm.get("author", "human"),
                                created=fm.get("created", utc_now()),
                            )
                        )

            session.commit()

    def ensure_indexes(self) -> None:
        for folder in self.list_project_dirs():
            sqlite = self.sqlite_path(folder)
            if not sqlite.exists():
                self.rebuild_index(folder)
                continue
            # simple mtime drift: if any json newer than sqlite, rebuild
            sqlite_mtime = sqlite.stat().st_mtime
            newer = False
            for path in folder.rglob("*"):
                if path.is_file() and path.suffix in {".json", ".md"} and "index.sqlite" not in path.name:
                    if path.stat().st_mtime > sqlite_mtime + 0.01:
                        newer = True
                        break
            if newer:
                self.rebuild_index(folder)

    def export_full_json(self, folder: Path) -> dict[str, Any]:
        projekt = self.load_projekt(folder)
        struktur = self.load_struktur(folder)
        fragen = self.load_fragen(folder)
        chapters_out = []
        for chapter in self.list_chapters(folder):
            chapter = self._ensure_chapter_docs(chapter)
            prose = self.read_prose(folder, chapter)
            review_rel = chapter["documents"]["review"].get("file")
            review_md = None
            if review_rel and (folder / "kapitel" / review_rel).exists():
                review_md = strip_frontmatter((folder / "kapitel" / review_rel).read_text(encoding="utf-8"))
            # strip inline content refs for meta clarity but keep documents metadata
            meta = json.loads(normalize_json(chapter))
            chapters_out.append({"meta": meta, "prose_md": prose or None, "review_md": review_md})

        versions = []
        vroot = folder / "versionen"
        if vroot.exists():
            for vdir in sorted(vroot.iterdir()):
                if not vdir.is_dir():
                    continue
                for path in sorted(vdir.glob("v*.md")):
                    text = path.read_text(encoding="utf-8")
                    fm, body = parse_frontmatter(text)
                    doc_id = fm.get("document_id", vdir.name.replace("_", ":", 1))
                    owner_id, layer = doc_id.split(":", 1) if ":" in doc_id else (doc_id, "unknown")
                    owner = "chapter" if owner_id.startswith("ch-") else ("arc" if owner_id.startswith("arc-") else "project")
                    versions.append(
                        {
                            "document_ref": {"owner": owner, "owner_id": owner_id, "layer": layer},
                            "version": int(fm.get("version") or 0),
                            "author": fm.get("author", "human"),
                            "created": fm.get("created"),
                            "content_md": body,
                        }
                    )

        return {
            "schema_version": SCHEMA_VERSION,
            "exported_at": utc_now(),
            "project": projekt,
            "structure": struktur,
            "questions": fragen,
            "chapters": chapters_out,
            "versions": versions,
        }

    def import_full_json(self, payload: dict[str, Any], *, title_override: Optional[str] = None) -> dict[str, Any]:
        payload = migrate_document(payload)
        project = migrate_document(payload["project"])
        if title_override:
            project["title"] = title_override
        # refuse colliding project ids in this data dir
        for existing in self.list_project_dirs():
            try:
                if self.load_projekt(existing)["id"] == project["id"]:
                    raise ValueError(f"Project id {project['id']} already exists")
            except FileNotFoundError:
                continue
        base = slugify(title_override or project.get("title") or "import")
        folder = self.data_dir / base
        n = 2
        while folder.exists():
            folder = self.data_dir / f"{base}-{n}"
            n += 1
        folder.mkdir(parents=True)
        (folder / "kapitel").mkdir()
        (folder / "versionen").mkdir()
        (folder / "export").mkdir()
        (folder / "logs").mkdir()

        atomic_write_json(
            folder / "meta.json",
            {
                "schema_version": SCHEMA_VERSION,
                "project_id": project["id"],
                "slug": folder.name,
                "created": project.get("created", utc_now()),
                "updated": utc_now(),
            },
        )
        atomic_write_json(folder / "projekt.json", project)
        atomic_write_json(folder / "struktur.json", migrate_document(payload["structure"]))
        atomic_write_json(folder / "fragen.json", migrate_document(payload["questions"]))

        for ch in payload.get("chapters", []):
            meta = migrate_document(ch["meta"])
            meta = self._ensure_chapter_docs(meta)
            self._write_chapter_file(folder, meta)
            if ch.get("prose_md") is not None:
                # write without bumping version beyond stored
                num = int(meta["number"])
                rel = meta["documents"]["prose"].get("file") or f"{num:03d}.prosa.md"
                body = render_frontmatter(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "chapter_id": meta["id"],
                        "layer": "prose",
                        "version": meta["documents"]["prose"].get("version", 1),
                        "author": "human",
                        "updated": meta["documents"]["prose"].get("updated") or utc_now(),
                    },
                    ch["prose_md"],
                )
                atomic_write_text(folder / "kapitel" / rel, body)
            if ch.get("review_md") is not None:
                num = int(meta["number"])
                rel = meta["documents"]["review"].get("file") or f"{num:03d}.lektorat.md"
                body = render_frontmatter(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "chapter_id": meta["id"],
                        "layer": "review",
                        "version": meta["documents"]["review"].get("version", 1),
                        "author": "human",
                        "updated": meta["documents"]["review"].get("updated") or utc_now(),
                    },
                    ch["review_md"],
                )
                atomic_write_text(folder / "kapitel" / rel, body)

        for ver in payload.get("versions", []):
            ref = ver["document_ref"]
            document_id = f"{ref['owner_id']}:{ref['layer']}"
            self._append_version(
                folder,
                document_id,
                int(ver["version"]),
                ver.get("content_md", ""),
                ver.get("author", "human"),
            )
            # fix created timestamp in written file
            vdir = folder / "versionen" / document_id.replace(":", "_")
            path = vdir / f"v{int(ver['version']):04d}.md"
            body = render_frontmatter(
                {
                    "schema_version": SCHEMA_VERSION,
                    "document_id": document_id,
                    "version": int(ver["version"]),
                    "author": ver.get("author", "human"),
                    "created": ver.get("created") or utc_now(),
                },
                ver.get("content_md", ""),
            )
            atomic_write_text(path, body)

        self.rebuild_index(folder)
        return self.load_projekt(folder)


def derive_chapter_status(chapter: dict[str, Any], folder: Optional[Path] = None) -> str:
    docs = chapter.get("documents") or {}
    review = docs.get("review") or {}
    if folder is not None:
        rel = review.get("file")
        if rel and (folder / "kapitel" / rel).exists() and (folder / "kapitel" / rel).stat().st_size > 0:
            return "reviewed"
    prose = docs.get("prose") or {}
    if int(prose.get("words") or 0) > 0:
        return "prose"
    if folder is not None:
        # check file
        rel = prose.get("file")
        if rel and (folder / "kapitel" / rel).exists():
            content = strip_frontmatter((folder / "kapitel" / rel).read_text(encoding="utf-8"))
            if word_count(content) > 0:
                return "prose"
    beats = (docs.get("beats") or {}).get("content") or ""
    if beats.strip():
        return "beats"
    summary = (docs.get("summary") or {}).get("content") or ""
    if summary.strip():
        return "summary"
    return "empty"


def render_frontmatter(meta: dict[str, Any], body: str) -> str:
    lines = ["---"]
    for k, v in meta.items():
        lines.append(f"{k}: {v}")
    lines.append("---")
    lines.append("")
    lines.append(body.rstrip() + ("\n" if body else ""))
    return "\n".join(lines)


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    fm: dict[str, Any] = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip()
    body = parts[2].lstrip("\n")
    return fm, body


def strip_frontmatter(text: str) -> str:
    _, body = parse_frontmatter(text)
    return body

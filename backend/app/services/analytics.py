from __future__ import annotations

from typing import Any

from app.persistence.io import word_count


def project_wordcounts(chapters: list[dict[str, Any]], prose_by_chapter: dict[str, str]) -> dict[str, Any]:
    by_strand: dict[str, int] = {}
    total = 0
    per_chapter = []
    for ch in chapters:
        text = prose_by_chapter.get(ch["id"], "")
        words = word_count(text)
        total += words
        sid = ch.get("strand_id") or "_none"
        by_strand[sid] = by_strand.get(sid, 0) + words
        per_chapter.append({"chapter_id": ch["id"], "number": ch.get("number"), "words": words})
    return {"total": total, "by_strand": by_strand, "chapters": per_chapter}


def dirty_count(chapters: list[dict[str, Any]], struktur: dict[str, Any]) -> int:
    n = 0
    for arc in struktur.get("arcs", []):
        if (arc.get("document") or {}).get("dirty"):
            n += 1
    for ch in chapters:
        docs = ch.get("documents") or {}
        for layer in ("summary", "beats", "prose", "review"):
            if (docs.get(layer) or {}).get("dirty"):
                n += 1
                break
    return n

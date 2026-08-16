from __future__ import annotations

from typing import Any


def _norm_fact(fact: str) -> str:
    return " ".join((fact or "").strip().lower().split())


def knowledge_at(
    chapters: list[dict[str, Any]],
    character_id: str,
    as_of_chapter_id: str,
) -> list[dict[str, Any]]:
    ordered = sorted(chapters, key=lambda c: (c.get("sort", 0), c.get("number", 0)))
    order_map = {c["id"]: i for i, c in enumerate(ordered)}
    if as_of_chapter_id not in order_map:
        raise KeyError(as_of_chapter_id)
    as_of = order_map[as_of_chapter_id]

    latest: dict[str, dict[str, Any]] = {}
    for ch in ordered:
        if order_map[ch["id"]] > as_of:
            break
        for beat in ch.get("character_beats", []):
            if beat.get("character_id") != character_id:
                continue
            for ke in beat.get("learns", []):
                key = _norm_fact(ke.get("fact", ""))
                if not key:
                    continue
                latest[key] = {
                    "id": ke.get("id"),
                    "fact": ke.get("fact", ""),
                    "source": ke.get("source", ""),
                    "certainty": ke.get("certainty", "weiss"),
                    "chapter_id": ch["id"],
                    "chapter_number": ch.get("number"),
                }
    return sorted(latest.values(), key=lambda x: (x.get("chapter_number") or 0, x.get("fact") or ""))


def relationship_timeline(
    chapters: list[dict[str, Any]],
    character_a_id: str,
    character_b_id: str,
) -> list[dict[str, Any]]:
    ordered = sorted(chapters, key=lambda c: (c.get("sort", 0), c.get("number", 0)))
    pair = {character_a_id, character_b_id}
    out = []
    for ch in ordered:
        for beat in ch.get("character_beats", []):
            a = beat.get("character_id")
            for rb in beat.get("relationships", []):
                b = rb.get("character_b_id")
                if {a, b} == pair:
                    out.append(
                        {
                            "chapter_id": ch["id"],
                            "number": ch.get("number"),
                            "title": ch.get("title"),
                            "from_character_id": a,
                            "to_character_id": b,
                            "change": rb.get("change", ""),
                            "new_state": rb.get("new_state", ""),
                        }
                    )
    return out

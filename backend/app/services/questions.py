from __future__ import annotations

from typing import Any, Optional

from app.persistence.io import OPEN_EVENT_KINDS


def chapter_order_map(chapters: list[dict[str, Any]]) -> dict[str, int]:
    ordered = sorted(chapters, key=lambda c: (c.get("sort", 0), c.get("number", 0)))
    return {c["id"]: i for i, c in enumerate(ordered)}


def events_up_to(
    question: dict[str, Any],
    as_of_order: int,
    order_map: dict[str, int],
) -> list[dict[str, Any]]:
    events = []
    for ev in question.get("events", []):
        ch_id = ev.get("chapter_id")
        if ch_id not in order_map:
            continue
        if order_map[ch_id] <= as_of_order:
            events.append(ev)
    events.sort(key=lambda e: (order_map[e["chapter_id"]], e.get("sort", 0)))
    return events


def is_open_after_events(events: list[dict[str, Any]]) -> bool:
    if not events:
        return False
    return events[-1]["kind"] in OPEN_EVENT_KINDS


def open_questions_at(
    fragen: dict[str, Any],
    chapters: list[dict[str, Any]],
    chapter_id: str,
) -> list[dict[str, Any]]:
    order_map = chapter_order_map(chapters)
    if chapter_id not in order_map:
        raise KeyError(chapter_id)
    as_of = order_map[chapter_id]
    open_qs = []
    for q in fragen.get("questions", []):
        evs = events_up_to(q, as_of, order_map)
        if is_open_after_events(evs):
            first_open_idx = None
            for ev in evs:
                if ev["kind"] in OPEN_EVENT_KINDS and first_open_idx is None:
                    first_open_idx = order_map[ev["chapter_id"]]
            open_qs.append(
                {
                    "id": q["id"],
                    "label": q.get("label"),
                    "type": q.get("type"),
                    "importance": q.get("importance", 1),
                    "status": q.get("status"),
                    "last_kind": evs[-1]["kind"],
                    "open_since_chapters": as_of - (first_open_idx or as_of),
                }
            )
    open_qs.sort(key=lambda x: (-int(x.get("importance") or 1), x.get("label") or ""))
    return open_qs


def tension_curve(
    fragen: dict[str, Any],
    chapters: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    ordered = sorted(chapters, key=lambda c: (c.get("sort", 0), c.get("number", 0)))
    curve = []
    for ch in ordered:
        opens = open_questions_at(fragen, chapters, ch["id"])
        weighted = sum(int(q.get("importance") or 1) for q in opens)
        curve.append(
            {
                "chapter_id": ch["id"],
                "number": ch.get("number"),
                "title": ch.get("title"),
                "open_count": len(opens),
                "weighted": weighted,
            }
        )
    return curve


def question_matrix(
    fragen: dict[str, Any],
    chapters: list[dict[str, Any]],
) -> dict[str, Any]:
    ordered = sorted(chapters, key=lambda c: (c.get("sort", 0), c.get("number", 0)))
    chapter_ids = [c["id"] for c in ordered]
    rows = []
    for q in fragen.get("questions", []):
        markers: dict[str, list[str]] = {cid: [] for cid in chapter_ids}
        for ev in q.get("events", []):
            cid = ev.get("chapter_id")
            if cid in markers:
                markers[cid].append(ev["kind"])
        rows.append(
            {
                "question_id": q["id"],
                "label": q.get("label"),
                "importance": q.get("importance", 1),
                "status": q.get("status"),
                "markers": markers,
            }
        )
    return {
        "chapters": [
            {"id": c["id"], "number": c.get("number"), "title": c.get("title")} for c in ordered
        ],
        "rows": rows,
    }


def unanswered_checklist(fragen: dict[str, Any]) -> list[dict[str, Any]]:
    items = [
        q
        for q in fragen.get("questions", [])
        if q.get("status") not in ("beantwortet", "fallengelassen")
    ]
    items.sort(key=lambda q: (-int(q.get("importance") or 1), q.get("label") or ""))
    return items

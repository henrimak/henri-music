from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.api.deps import get_store


def test_api_smoke(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    get_store.cache_clear()
    client = TestClient(app)

    assert client.get("/api/health").json()["ok"] is True
    p = client.post("/api/projects", json={"title": "API Roman"}).json()
    pid = p["id"]

    for i in range(3):
        client.post(f"/api/projects/{pid}/strands", json={"name": f"Strang {i}", "color": "#123456"})
    for i in range(10):
        client.post(f"/api/projects/{pid}/characters", json={"name": f"Figur {i}"})

    bulk = client.post(f"/api/projects/{pid}/chapters/bulk", json={"count": 60}).json()
    assert bulk["created"] == 60

    chapters = client.get(f"/api/projects/{pid}/chapters").json()
    assert len(chapters) == 60
    first = chapters[0]["id"]

    client.put(
        f"/api/projects/{pid}/chapters/{first}/documents/summary",
        json={"content": "Zwei Sätze Übersicht."},
    )
    client.put(
        f"/api/projects/{pid}/chapters/{first}/documents/beats",
        json={"content": "Ziel / Hindernis"},
    )
    client.put(
        f"/api/projects/{pid}/chapters/{first}/documents/prose",
        json={"content": "Es war still im Schacht.\n\nMara zählte die Nieten."},
    )

    q = client.post(f"/api/projects/{pid}/questions", json={"label": "Wer baut?", "importance": 2}).json()
    client.post(
        f"/api/projects/{pid}/questions/{q['id']}/events",
        json={"chapter_id": first, "kind": "gestellt"},
    )
    open_at = client.get(f"/api/projects/{pid}/analytics/questions/open-at/{first}").json()
    assert len(open_at) == 1

    chars = client.get(f"/api/projects/{pid}").json()["characters"]
    cid = chars[0]["id"]
    client.post(
        f"/api/projects/{pid}/chapters/{first}/character-beats",
        json={
            "character_id": cid,
            "learns": [{"fact": "Die Platte ist fremd", "source": "Scan", "certainty": "weiss"}],
            "relationships": [],
        },
    )
    knows = client.get(
        f"/api/projects/{pid}/analytics/knowledge/{cid}",
        params={"as_of_chapter_id": first},
    ).json()
    assert len(knows["knows"]) == 1

    # reorder
    ids = [c["id"] for c in chapters]
    ids = ids[1:] + ids[:1]
    reordered = client.put(f"/api/projects/{pid}/chapters/reorder", json={"ids": ids}).json()
    assert reordered[0]["id"] == ids[0]

    # rebuild after deleting sqlite
    store = get_store()
    folder = store.project_path(pid)
    store.sqlite_path(folder).unlink()
    assert client.post(f"/api/projects/{pid}/rebuild-index").json()["ok"] is True

    exported = client.post(f"/api/projects/{pid}/export/json").json()
    # import into same data dir needs different id — mutate
    exported["project"]["id"] = exported["project"]["id"] + "-copy"
    exported["project"]["title"] = "API Roman Copy"
    imported = client.post("/api/projects/import/json", json=exported).json()
    assert imported["title"] == "API Roman Copy"

    get_store.cache_clear()

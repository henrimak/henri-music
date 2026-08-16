from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

from app.config import settings
from app.persistence.store import ProjectStore


@lru_cache
def get_store() -> ProjectStore:
    return ProjectStore(Path(settings.data_dir).resolve())


def folder_for(project_id: str):
    store = get_store()
    try:
        return store.project_path(project_id)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

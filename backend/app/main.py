from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.api.deps import get_store
from app.config import settings


@asynccontextmanager
async def lifespan(_app: FastAPI):
    store = get_store()
    store.data_dir.mkdir(parents=True, exist_ok=True)
    store.ensure_indexes()
    yield


app = FastAPI(title="Manuskript-Werkbank", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    run()

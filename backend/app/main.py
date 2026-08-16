from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.api.routes_llm import router as llm_router
from app.api.deps import get_store
from app.config import settings


@asynccontextmanager
async def lifespan(_app: FastAPI):
    store = get_store()
    store.data_dir.mkdir(parents=True, exist_ok=True)
    store.ensure_indexes()
    # ensure default LLM profiles/prompts exist
    from app.llm.store import AppConfigStore

    AppConfigStore(settings.data_dir)
    yield


app = FastAPI(title="Manuskript-Werkbank", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(llm_router)


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    run()

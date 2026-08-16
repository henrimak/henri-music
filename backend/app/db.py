from __future__ import annotations

from sqlmodel import Session, SQLModel, create_engine, text

_engines: dict[str, object] = {}


def get_engine(sqlite_path: str):
    if sqlite_path not in _engines:
        engine = create_engine(
            f"sqlite:///{sqlite_path}",
            connect_args={"check_same_thread": False},
        )
        with engine.connect() as conn:
            conn.execute(text("PRAGMA journal_mode=WAL"))
            conn.execute(text("PRAGMA foreign_keys=ON"))
            conn.commit()
        SQLModel.metadata.create_all(engine)
        _engines[sqlite_path] = engine
    return _engines[sqlite_path]


def get_session(sqlite_path: str) -> Session:
    return Session(get_engine(sqlite_path))


def dispose_engine(sqlite_path: str) -> None:
    engine = _engines.pop(sqlite_path, None)
    if engine is not None:
        engine.dispose()  # type: ignore[attr-defined]

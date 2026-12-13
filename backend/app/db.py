from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import ensure_dirs, settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None) -> Engine:
    if url is None:
        ensure_dirs()
        url = f"sqlite:///{settings.db_path}"
    eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

    @event.listens_for(eng, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    return eng


class Database:
    """Holds the engine/session factory so tests can swap in a temp DB."""

    def __init__(self) -> None:
        self.engine: Engine | None = None
        self.SessionLocal: sessionmaker[Session] | None = None
        # PRD 6.2/10.3: the Pi serialises every state-changing operation. One
        # process-wide lock makes each tap/correction/publish a single atomic
        # critical section (SQLite allows one writer anyway).
        self.write_lock = threading.RLock()

    def init(self, url: str | None = None) -> None:
        self.engine = make_engine(url)
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False)

    def session(self) -> Session:
        assert self.SessionLocal is not None, "Database not initialised"
        return self.SessionLocal()


db = Database()


def get_session() -> Iterator[Session]:
    s = db.session()
    try:
        yield s
    finally:
        s.close()


@contextmanager
def write_tx() -> Iterator[Session]:
    """Serialised read-modify-write transaction. Commit on success, rollback on error."""
    with db.write_lock:
        s = db.session()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

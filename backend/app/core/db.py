"""Database engine and sessions. PostgreSQL only; there is no other database."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def _normalise(uri: str) -> str:
    # Accept plain postgresql:// addresses and use the psycopg 3 driver.
    if uri.startswith("postgresql://"):
        return "postgresql+psycopg://" + uri[len("postgresql://") :]
    return uri


@lru_cache
def get_engine() -> Engine:
    # Sessions run in UTC so stored and returned times are UTC (TR-BE-09).
    return create_engine(
        _normalise(get_settings().SQLALCHEMY_DATABASE_URI),
        pool_pre_ping=True,
        # Errors and logs never repeat bound values (names, mobiles): review #45 F1, AC4.
        hide_parameters=True,
        connect_args={"options": "-c timezone=UTC"},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()

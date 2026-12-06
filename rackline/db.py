from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from rackline.config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url):
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    return engine


engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db(bind=engine):
    from rackline import models  # noqa: F401

    Base.metadata.create_all(bind)


def db_session():
    with SessionLocal() as session:
        yield session

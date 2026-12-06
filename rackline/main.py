import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from rackline import __version__
from rackline.config import get_settings
from rackline.db import SessionLocal, db_session, init_db
from rackline.routes.pages import router
from rackline.web import PACKAGE

logger = logging.getLogger(__name__)


async def refresh_demo(settings):
    from rackline.services.demo import reset_local_demo

    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(reset_local_demo, settings, SessionLocal)
        except Exception:
            logger.exception("Hourly Rackline demo reset failed")


@asynccontextmanager
async def lifespan(app):
    init_db()
    settings = get_settings()
    reset = asyncio.create_task(refresh_demo(settings)) if settings.demo_mode else None
    try:
        yield
    finally:
        if reset:
            reset.cancel()
            with suppress(asyncio.CancelledError):
                await reset


app = FastAPI(title="Rackline", version=__version__, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static")
app.include_router(router)


@app.get("/health")
def health(db: Session = Depends(db_session)):
    try:
        db.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ok", "version": __version__, "db": "ok"}

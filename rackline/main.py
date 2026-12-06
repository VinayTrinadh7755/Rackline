from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from rackline import __version__
from rackline.db import db_session, init_db

PACKAGE = Path(__file__).parent
templates = Jinja2Templates(directory=PACKAGE / "templates")


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(title="Rackline", version=__version__, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static")


@app.get("/health")
def health(db: Session = Depends(db_session)):
    try:
        db.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ok", "version": __version__, "db": "ok"}

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect

from app.agents.llm import BadAnswer, ModelDown
from app.api.routes import router
from app.config import settings
from app.db import SessionLocal, engine
from app.security import user_for_token
from app.services import ai_review, detector, privacy, scenario, workflow
from app.services.external import ServiceDown
from app.services.importer import BadFile
from app.services.realtime import hub
from app.services.workflow import Conflict

log = logging.getLogger(__name__)


def prepare() -> None:
    config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
    tables = inspect(engine).get_table_names()
    if "users" in tables and "alembic_version" not in tables:  # a database made by the first version
        command.stamp(config, "0001")
    command.upgrade(config, "head")
    with SessionLocal() as db:
        scenario.seed(db)
        scenario.recover(db)


def daily_cleanup() -> None:
    with SessionLocal() as db:
        privacy.anonymise_old_requests(db)


def check_supplies() -> None:
    """Stocks run down without any event, so look at them from time to time."""
    with workflow.LOCK, SessionLocal() as db:
        workflow.replan(db, "Regular check of supplies")
        db.commit()
    hub.publish("recommendations", workflow.GOV)


async def every(seconds: float, work, first: bool) -> None:
    while True:
        if first:
            try:
                await run_in_threadpool(work)
            except Exception:
                log.exception("%s failed and will run again later", work.__name__)
        first = True
        await asyncio.sleep(seconds)


@asynccontextmanager
async def lifespan(_: FastAPI):
    hub.loop = asyncio.get_running_loop()
    await run_in_threadpool(prepare)
    jobs = [asyncio.create_task(every(24 * 3600, daily_cleanup, True)), asyncio.create_task(every(600, check_supplies, False))]
    if settings.DETECT_MINUTES > 0:
        jobs.append(asyncio.create_task(every(settings.DETECT_MINUTES * 60, detector.check, True)))
    ai_review.start()
    yield
    ai_review.stop()
    for job in jobs:
        job.cancel()
    scenario.stop_all()


app = FastAPI(title=settings.PROJECT_NAME, version=settings.VERSION, lifespan=lifespan,
              openapi_url=f"{settings.API_PREFIX}/openapi.json")
app.include_router(router, prefix=settings.API_PREFIX)


def _error(status: int):
    async def handler(_, exc):
        return JSONResponse({"detail": str(exc)}, status)
    return handler


app.add_exception_handler(Conflict, _error(409))
app.add_exception_handler(BadFile, _error(422))
for down in (ServiceDown, ModelDown, BadAnswer):
    app.add_exception_handler(down, _error(502))
app.add_exception_handler(LookupError, _error(404))
app.add_exception_handler(PermissionError, _error(403))


@app.exception_handler(RequestValidationError)
async def _bad_input(_, exc: RequestValidationError):
    """Leaves the input out of the answer: it may hold a password, or NaN, which JSON cannot carry."""
    return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"].removeprefix("Value error, ")} for e in exc.errors()]}, 422)


def _identify(token: str) -> tuple[int, str] | None:
    with SessionLocal() as db:
        user = user_for_token(db, token)
        return (user.id, user.role) if user else None


@app.websocket("/ws")
async def updates(socket: WebSocket):
    """The first message must be the login token, which keeps it out of URLs and server logs."""
    await socket.accept()
    try:
        who = await run_in_threadpool(_identify, await asyncio.wait_for(socket.receive_text(), 10))
        if not who:
            await socket.close(4401)
            return
        hub.clients[socket] = who
        await socket.send_json({"changed": "everything"})
        while True:
            await socket.receive_text()
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        hub.clients.pop(socket, None)


if settings.FRONTEND_DIST.is_dir():  # the built website, so one command runs everything
    app.mount("/", StaticFiles(directory=settings.FRONTEND_DIST, html=True))

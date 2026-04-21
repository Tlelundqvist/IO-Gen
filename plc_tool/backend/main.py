import logging
from contextlib import asynccontextmanager
from logging.handlers import TimedRotatingFileHandler
import os
from pathlib import Path
import sys

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from plc_tool.backend.database import init_db
from plc_tool.backend.routers import generate, gvl, hardware, modules, projects, reports


def _setup_logging() -> None:
    log_dir = Path.home() / ".plc_tool"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(
        str(log_dir / "plc_tool.log"),
        when="midnight",
        backupCount=7,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.root.addHandler(handler)
    logging.root.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _setup_logging()
    init_db()
    yield


app = FastAPI(title="PLC Tool", version="0.2.0", lifespan=lifespan)

app.include_router(projects.router, prefix="/api/projects", tags=["projects"])
app.include_router(gvl.router,      prefix="/api/gvl",      tags=["gvl"])
app.include_router(hardware.router, prefix="/api/hardware", tags=["hardware"])
app.include_router(modules.router,  prefix="/api/modules",  tags=["modules"])
app.include_router(generate.router, prefix="/api",          tags=["generate"])
app.include_router(reports.router,  prefix="/api/reports",  tags=["reports"])


@app.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    logging.exception("Unhandled: %s %s", request.method, request.url)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


def get_static_dir() -> Path:
    configured = os.environ.get("PLC_TOOL_STATIC_DIR")
    if configured:
        return Path(configured)
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS")) / "static"
    package_static = Path(__file__).parent / "static"
    if package_static.exists():
        return package_static
    return Path(__file__).parent.parent / "frontend"


_frontend = get_static_dir()
if _frontend.exists():
    app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="static")

import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.routers import portal, modules, intel, google_studio, assistant, library, voice, preferences, keto_coach, nuance
from app.config import settings
from app.services.library_catalog import index_archive

logger = logging.getLogger(__name__)

app = FastAPI(title="Carolina Dashboard")
app.include_router(portal.router)
app.include_router(modules.router)
app.include_router(intel.router)
app.include_router(google_studio.router)
app.include_router(assistant.router)
app.include_router(library.router)
app.include_router(voice.router)
app.include_router(preferences.router)
app.include_router(keto_coach.router)
app.include_router(nuance.router)

# Hold a reference so the task is not garbage-collected mid-run.
_index_task: asyncio.Task | None = None


async def _background_index() -> None:
    """Index the local reference archive without blocking startup.

    A full scan of the multi-GB ../references mount can take minutes;
    the dashboard serves immediately and the manual
    /api/library/reindex endpoint refreshes on demand.
    """
    if not settings.CAROLINA_LIBRARY_ROOT.is_dir():
        return
    try:
        indexed = index_archive()
        logger.info("Startup library indexing complete: %s assets", indexed)
    except Exception:
        logger.exception("Background library indexing failed")


@app.on_event("startup")
async def schedule_index_local_library():
    global _index_task
    if _index_task is None or _index_task.done():
        _index_task = asyncio.create_task(_background_index())

app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Brand assets volume (CAROLINA_ASSETS_DIR, default ../public/assets in
# local dev; Docker mounts it wherever compose points).
_assets_dir = settings.CAROLINA_ASSETS_DIR
if not _assets_dir.is_absolute():
    _assets_dir = (Path(__file__).resolve().parent.parent / _assets_dir).resolve()
if _assets_dir.is_dir():
    app.mount("/caro_assets", StaticFiles(directory=str(_assets_dir)), name="caro_assets")
else:
    logger.warning("caro_assets directory %s not found; /caro_assets not mounted", _assets_dir)

@app.get("/health")
def health():
    return {"status": "ok"}

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.routers import portal, modules, intel, google_studio


app = FastAPI(title="Carolina Dashboard")
app.include_router(portal.router)
app.include_router(modules.router)
app.include_router(intel.router)
app.include_router(google_studio.router)

app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Mount brand assets volume (available inside Docker at /app/caro_assets)
try:
    app.mount("/caro_assets", StaticFiles(directory="/app/caro_assets"), name="caro_assets")
except Exception:
    # Path does not exist outside Docker (local dev without the volume); skip gracefully
    pass

@app.get("/health")
def health():
    return {"status": "ok"}

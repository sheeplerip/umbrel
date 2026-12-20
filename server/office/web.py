"""Umbrel web application and administration dashboard."""
import asyncio
from fastapi.responses import HTMLResponse
from . import main as core
from .baseline import router as baseline_router, init_schema
from .complete import router as complete_router, backup_scheduler
from .ui import UI

if not core.TOKEN:
    raise RuntimeError("OFFICE_API_TOKEN must be set; refusing to start without initial setup authentication.")

app=core.app
app.include_router(baseline_router)
app.include_router(complete_router)
_backup_task=None

@app.on_event("startup")
def initialize_office():
    global _backup_task
    init_schema()
    _backup_task=asyncio.create_task(backup_scheduler())

@app.on_event("shutdown")
async def stop_backup_scheduler():
    global _backup_task
    if _backup_task:
        _backup_task.cancel()
        try: await _backup_task
        except asyncio.CancelledError: pass

@app.get("/",response_class=HTMLResponse,include_in_schema=False)
def home():
    return UI

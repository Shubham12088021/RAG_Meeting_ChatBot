import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import update

from . import auth
from .config import ORIGINS, ROOT
from .database import Meeting, Session, initialize_database
from .routes import live, meetings, sharing
from .services.bot import bots


@asynccontextmanager
async def lifespan(app):
    initialize_database()
    if (ROOT / ".runtime/browsers").exists():
        os.environ.setdefault(
            "PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".runtime/browsers")
        )
    with Session.begin() as db:
        db.execute(
            update(Meeting)
            .where(
                Meeting.status.in_(
                    ["transcribing", "indexing", "recording", "processing"]
                )
            )
            .values(
                status="interrupted",
                detail="The server stopped. Saved transcript segments are available.",
            )
        )
    try:
        yield
    finally:
        for mid in list(bots.tasks):
            await bots.leave(mid)
        await bots.drain()


app = FastAPI(
    title="RAG-Based AI Meeting Knowledge Assistant", version="1.0", lifespan=lifespan
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth.router)
app.include_router(meetings.router)
app.include_router(live.router)
app.include_router(sharing.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


dist = ROOT / "frontend/dist"
if (dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def dashboard(path: str):
    if path.startswith(("api/", "ws/", "assets/")):
        raise HTTPException(404, "Not found.")
    if not (dist / "index.html").is_file():
        raise HTTPException(
            503, "Build the frontend or open the Vite development server."
        )
    return FileResponse(dist / "index.html")

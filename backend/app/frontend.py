"""Serve the built frontend when it is available."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def serve_frontend(app: FastAPI, directory: Path, api_prefix: str) -> None:
    index = directory / "index.html"
    if not index.is_file():
        return
    assets = directory / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend_page(path: str):
        prefix = api_prefix.strip("/")
        if path == prefix or path.startswith(prefix + "/"):
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(index)

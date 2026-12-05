from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import api_router
from .config import DESIGN_PATH, ROOT
from .db import init_db

app = FastAPI(title="DeepStock", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router, prefix="/api")


@app.on_event("startup")
async def _startup() -> None:
    init_db()

    # 后台预热巨潮简称→代码表；失败不影响服务启动
    async def _warm() -> None:
        try:
            from .sources import cninfo

            await cninfo._ensure_stock_maps()
        except Exception:  # noqa: BLE001
            pass

    import asyncio

    asyncio.create_task(_warm())


@app.get("/api/health")
def health():
    return {"ok": True, "service": "deepstock"}


@app.get("/api/design")
def design():
    import json

    return json.loads(DESIGN_PATH.read_text(encoding="utf-8"))


# 可选：托管前端构建产物
_dist = ROOT / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/")
    def index():
        return FileResponse(_dist / "index.html")


def run() -> None:
    import uvicorn

    from .config import API_HOST, API_PORT

    uvicorn.run("app.main:app", host=API_HOST, port=API_PORT, reload=True)


if __name__ == "__main__":
    run()
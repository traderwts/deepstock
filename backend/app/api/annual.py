from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..sources.annual_store import ANNUAL_TEXT_DIR, list_cached_codes, load_annual_text
from ..sources.annual_sync import sync_one_annual

router = APIRouter()


class SyncBody(BaseModel):
    codes: list[str] = Field(default_factory=list)
    force: bool = False


@router.get("/annual/status")
def annual_status():
    codes = sorted(list_cached_codes())
    return {
        "cached_count": len(codes),
        "cached_codes": codes,
        "dir": str(ANNUAL_TEXT_DIR),
    }


@router.get("/annual/{code}")
def annual_one(code: str):
    item = load_annual_text(code)
    if not item:
        return {"item": None, "has_body": False}
    return {
        "item": {
            "code": item.get("code"),
            "title": item.get("title"),
            "excerpt": item.get("excerpt"),
            "has_body": item.get("has_body"),
            "path": item.get("path"),
        },
        "has_body": bool(item.get("has_body")),
    }


@router.post("/annual/sync")
async def annual_sync(body: SyncBody):
    """慢同步若干只：抽完删 PDF。适合手动补库，别一次塞太多。"""
    results = []
    for code in body.codes[:10]:
        results.append(await sync_one_annual(code, force=body.force))
    return {"results": results}

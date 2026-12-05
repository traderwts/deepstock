from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import get_db
from ..services import merge_service

router = APIRouter()


class DecideBody(BaseModel):
    accept: bool


@router.get("/merges/pending")
def pending():
    with get_db() as conn:
        return {"items": merge_service.list_pending_merges(conn)}


@router.post("/merges/pending/{pending_id}")
def decide(pending_id: int, body: DecideBody):
    with get_db() as conn:
        result = merge_service.decide_pending(conn, pending_id, body.accept)
        if not result.get("ok"):
            raise HTTPException(404, result.get("message") or "失败")
        return result
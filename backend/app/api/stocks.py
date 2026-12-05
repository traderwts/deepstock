from __future__ import annotations

from fastapi import APIRouter

from ..db import get_db
from ..services import concept_store as store

router = APIRouter()


@router.get("/stocks/{code}")
def stock_page(code: str):
    with get_db() as conn:
        return store.get_stock_page(conn, code)
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from ..db import get_db, row_to_dict
from ..pipeline.runner import run_daily_update

router = APIRouter()


@router.post("/daily/run")
async def daily_run():
    return await run_daily_update()


@router.get("/daily/latest")
def daily_latest():
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM ingest_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return {"item": None}
        item = row_to_dict(row)
        try:
            item["summary"] = json.loads(item.get("summary_json") or "{}")
        except json.JSONDecodeError:
            item["summary"] = {}
        return {"item": item}
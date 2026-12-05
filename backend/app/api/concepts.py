from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..db import get_db
from ..services import concept_store as store
from ..services import merge_service

router = APIRouter()


class WatchBody(BaseModel):
    watched: bool


class AliasBody(BaseModel):
    alias: str


class SplitBody(BaseModel):
    alias: str


class ConclusionBody(BaseModel):
    conclusion: str


@router.get("/concepts")
def list_concepts(tab: str = Query("all"), q: str | None = None):
    with get_db() as conn:
        return {"items": store.list_concepts(conn, tab=tab, q=q)}


@router.get("/concepts/{concept_id}")
def get_concept(concept_id: int):
    with get_db() as conn:
        c = store.get_concept(conn, concept_id)
        if not c:
            raise HTTPException(404, "概念不存在")
        # 最近一次自动合并提示
        merge = conn.execute(
            "SELECT * FROM merge_log WHERE to_id=? AND reverted=0 AND decided_by='llm' ORDER BY id DESC LIMIT 1",
            (concept_id,),
        ).fetchone()
        c["recent_auto_merge"] = dict(merge) if merge else None
        return c


@router.post("/concepts/{concept_id}/watch")
def watch_concept(concept_id: int, body: WatchBody):
    with get_db() as conn:
        conn.execute(
            "UPDATE concepts SET watched=? WHERE id=?",
            (1 if body.watched else 0, concept_id),
        )
    return {"ok": True}


@router.post("/concepts/{concept_id}/conclusion")
def save_conclusion(concept_id: int, body: ConclusionBody):
    """保存搜索时的用户可见结论，广场原样展示，不做二次严谨改写。"""
    with get_db() as conn:
        c = store.get_concept(conn, concept_id)
        if not c:
            raise HTTPException(404, "概念不存在")
        store.set_conclusion(conn, concept_id, body.conclusion)
    return {"ok": True}


@router.post("/concepts/rebuild-from-searches")
def rebuild_from_searches():
    """用已完成搜索结果全量重录概念广场。"""
    from ..services.plaza_persist import rebuild_plaza_from_search_runs

    with get_db() as conn:
        stats = rebuild_plaza_from_search_runs(conn)
    return {"ok": True, **stats}


@router.delete("/concepts/{concept_id}")
def delete_concept(concept_id: int):
    with get_db() as conn:
        ok = store.delete_concept(conn, concept_id)
        if not ok:
            raise HTTPException(404, "概念不存在")
    return {"ok": True}


@router.post("/concepts/{concept_id}/aliases")
def add_alias(concept_id: int, body: AliasBody):
    with get_db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
            (concept_id, body.alias.strip(), "manual"),
        )
    return {"ok": True}


@router.post("/concepts/{concept_id}/split-alias")
def split_alias(concept_id: int, body: SplitBody):
    with get_db() as conn:
        new_id = merge_service.split_alias_to_new_concept(
            conn, concept_id=concept_id, alias=body.alias.strip()
        )
    return {"ok": True, "new_concept_id": new_id}


@router.post("/concepts/{concept_id}/undo-merge")
def undo_merge(concept_id: int):
    with get_db() as conn:
        return merge_service.revert_last_merge(conn, concept_id)
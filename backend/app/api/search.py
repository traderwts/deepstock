from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db, row_to_dict
from ..pipeline.progress import set_progress
from ..pipeline.runner import continue_search_after_selection, run_concept_search
from ..services import concept_store as store

router = APIRouter()


class SearchBody(BaseModel):
    query: str = Field(min_length=1)
    # 默认直接求证，不再停在名单闸门
    pause_after_hypothesis: bool = False
    include_jiuyan: bool = True
    async_mode: bool = True


class ContinueBody(BaseModel):
    run_id: int
    selected_stocks: list[dict[str, str]]
    async_mode: bool = True


class DeepDiveBody(BaseModel):
    question: str
    concept_id: int | None = None


class ScopedAskBody(BaseModel):
    scope: str = Field(pattern="^(chain|stock)$")
    question: str = Field(min_length=1)
    concept_id: int | None = None
    code: str | None = None
    name: str | None = None


class FinalizeBody(BaseModel):
    question: str
    mode: str = "concept_stocks"
    free_weight: float = 0.25
    strict_weight: float = 0.75
    free_draft: str = ""
    phase: str = Field(default="hypothesis", pattern="^(hypothesis|materials)$")
    payload: dict = Field(default_factory=dict)


async def _run_search_job(
    run_id: int,
    query: str,
    *,
    pause: bool,
    include_jiuyan: bool,
) -> None:
    try:
        result = await run_concept_search(
            query,
            source="manual_search",
            run_id=run_id,
            pause_after_hypothesis=pause,
            include_jiuyan=include_jiuyan,
        )
        with get_db() as conn:
            stage = result.get("stage") or "done"
            status = "awaiting_selection" if stage == "awaiting_selection" else "done"
            store.search_run_update(
                conn,
                run_id,
                result_json=json.dumps(result, ensure_ascii=False),
                status=status,
                stage=stage,
                progress=100 if status == "done" else 80,
                progress_label="完成" if status == "done" else "等待确认名单",
                concept_id=result.get("concept_id"),
            )
    except Exception as exc:  # noqa: BLE001
        set_progress(
            run_id,
            stage="error",
            message=str(exc),
            progress=100,
            progress_label="失败",
            status="error",
        )
        with get_db() as conn:
            store.search_run_update(
                conn,
                run_id,
                result_json=json.dumps({"error": str(exc)}, ensure_ascii=False),
            )


async def _run_continue_job(run_id: int, stocks: list[dict[str, str]]) -> None:
    try:
        result = await continue_search_after_selection(run_id, stocks)
        with get_db() as conn:
            store.search_run_update(
                conn,
                run_id,
                result_json=json.dumps(result, ensure_ascii=False),
                status="done",
                stage="done",
                progress=100,
                progress_label="完成",
            )
    except Exception as exc:  # noqa: BLE001
        set_progress(
            run_id,
            stage="error",
            message=str(exc),
            progress=100,
            progress_label="失败",
            status="error",
        )


@router.post("/search")
async def start_search(body: SearchBody, background: BackgroundTasks):
    query = body.query.strip()
    if not query:
        raise HTTPException(400, "查询不能为空")

    if body.async_mode:
        with get_db() as conn:
            run_id = store.create_search_run(conn, query, "manual_search")
        set_progress(
            run_id,
            stage="boot",
            message="已排队，即将开始深度思考",
            progress=1,
            progress_label="排队",
            status="running",
        )
        background.add_task(
            _run_search_job,
            run_id,
            query,
            pause=body.pause_after_hypothesis,
            include_jiuyan=body.include_jiuyan,
        )
        return {
            "run_id": run_id,
            "stage": "boot",
            "async": True,
            "status": "running",
            "progress": 1,
            "progress_label": "排队",
        }

    if body.pause_after_hypothesis:
        return await run_concept_search(
            query,
            source="manual_search",
            pause_after_hypothesis=True,
            include_jiuyan=body.include_jiuyan,
        )
    return await run_concept_search(
        query,
        source="manual_search",
        pause_after_hypothesis=False,
        include_jiuyan=body.include_jiuyan,
    )


@router.post("/search/continue")
async def continue_search(body: ContinueBody, background: BackgroundTasks):
    if not body.selected_stocks:
        raise HTTPException(400, "请至少保留一只候选股票")
    with get_db() as conn:
        row = conn.execute("SELECT id FROM search_runs WHERE id=?", (body.run_id,)).fetchone()
        if not row:
            raise HTTPException(404, "search_run 不存在")
    if body.async_mode:
        set_progress(
            body.run_id,
            stage="announcements",
            message="开始公告收窄与财报求证",
            progress=85,
            progress_label="材料层",
            status="running",
        )
        background.add_task(_run_continue_job, body.run_id, body.selected_stocks)
        return {
            "run_id": body.run_id,
            "stage": "announcements",
            "async": True,
            "status": "running",
            "progress": 85,
        }
    try:
        return await continue_search_after_selection(body.run_id, body.selected_stocks)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/search/runs/{run_id}")
def get_run(run_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM search_runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(404, "任务不存在")
        data = row_to_dict(row) or {}
        status = data.get("status") or ""
        # 进行中轮询只回进度，避免把整包假说 JSON 反复拉爆前端
        if status in {"running", "awaiting_selection"}:
            data.pop("result_json", None)
            data.pop("hypothesis_json", None)
            data["result"] = None
            data["hypothesis"] = None
            return data
        result = None
        if data.get("result_json"):
            try:
                result = json.loads(data["result_json"])
            except json.JSONDecodeError:
                result = None
        hypo = None
        if data.get("hypothesis_json"):
            try:
                hypo = json.loads(data["hypothesis_json"])
            except json.JSONDecodeError:
                hypo = None
        data["result"] = result
        data["hypothesis"] = hypo
        # 完成后再去掉原始大字段，前端用 result/hypothesis
        data.pop("result_json", None)
        data.pop("hypothesis_json", None)
        return data


@router.get("/search/global")
def global_search(q: str):
    with get_db() as conn:
        concepts = store.list_concepts(conn, q=q)
        stocks = conn.execute(
            """SELECT DISTINCT code, name FROM concept_stocks
               WHERE code LIKE ? OR name LIKE ? LIMIT 30""",
            (f"%{q}%", f"%{q}%"),
        ).fetchall()
        evidence = conn.execute(
            """SELECT id, concept_id, code, title, excerpt, kind FROM evidence
               WHERE excerpt LIKE ? OR title LIKE ? LIMIT 30""",
            (f"%{q}%", f"%{q}%"),
        ).fetchall()
        return {
            "concepts": concepts,
            "stocks": [dict(s) for s in stocks],
            "evidence": [dict(e) for e in evidence],
        }


@router.post("/ask")
async def ask(body: DeepDiveBody):
    """三 LLM 对话入口：路由 → 默认双开 → 终裁短输出。"""
    from ..pipeline.tri_llm import answer_question

    q = (body.question or "").strip()
    if not q or set(q) <= {"?", "？"}:
        raise HTTPException(400, "问题为空或编码异常，请重新输入中文主题")
    try:
        return await answer_question(q, concept_id=body.concept_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"问答失败：{type(exc).__name__}: {exc}") from exc


@router.post("/ask/finalize")
async def ask_finalize(body: FinalizeBody):
    """假说/材料阶段到达后，按权重再终裁一次短结果。"""
    from ..pipeline.tri_llm import finalize_with_hypothesis, finalize_with_materials

    if body.phase == "materials":
        answer = await finalize_with_materials(
            body.question,
            mode=body.mode,
            free_weight=body.free_weight,
            strict_weight=body.strict_weight,
            free_draft=body.free_draft,
            result=body.payload,
        )
    else:
        answer = await finalize_with_hypothesis(
            body.question,
            mode=body.mode,
            free_weight=body.free_weight,
            strict_weight=body.strict_weight,
            free_draft=body.free_draft,
            hypothesis=body.payload,
        )
    return {"answer": answer}


@router.post("/ask/scoped")
async def ask_scoped(body: ScopedAskBody):
    """产业链提问 / 个股提问（人话分点）。"""
    import json as _json

    from ..config import PROMPTS_DIR
    from ..llm.client import chat_text
    from ..llm.templates import fill_template
    from ..sources import performance_web, web_search

    q = body.question.strip()
    concept = None
    with get_db() as conn:
        if body.concept_id:
            concept = store.get_concept(conn, body.concept_id)

    if body.scope == "chain":
        if not concept:
            raise HTTPException(400, "产业链提问需要 concept_id")
        prompt = _json.loads((PROMPTS_DIR / "ask_chain.json").read_text(encoding="utf-8"))
        chain = [
            {"name": n.get("name"), "layer": n.get("layer")}
            for n in (concept.get("chain") or [])[:30]
        ]
        stocks = [
            {
                "code": s.get("code"),
                "name": s.get("name"),
                "layer": s.get("chain_layer"),
                "relation": s.get("relation"),
            }
            for s in (concept.get("stocks") or [])[:40]
        ]
        answer = await chat_text(
            prompt["system"],
            fill_template(
                prompt["user_template"],
                concept_name=concept.get("canonical_name") or "",
                definition=(concept.get("definition") or "")[:500],
                chain=_json.dumps(chain, ensure_ascii=False),
                stocks=_json.dumps(stocks, ensure_ascii=False),
                question=q,
            ),
            temperature=0.3,
        )
        return {"scope": "chain", "answer": (answer or "").strip()}

    # stock
    code = (body.code or "").strip()
    name = (body.name or "").strip()
    if not (code or name):
        raise HTTPException(400, "个股提问需要 code 或 name")
    prompt = _json.loads((PROMPTS_DIR / "ask_stock.json").read_text(encoding="utf-8"))
    relation = ""
    evidence = []
    concept_name = (concept or {}).get("canonical_name") or ""
    if concept:
        for s in concept.get("stocks") or []:
            if (code and s.get("code") == code) or (name and s.get("name") == name):
                relation = s.get("relation") or ""
                name = name or s.get("name") or ""
                code = code or s.get("code") or ""
                break
        evidence = [
            {
                "title": e.get("title"),
                "excerpt": (e.get("excerpt") or "")[:160],
                "kind": e.get("kind"),
            }
            for e in (concept.get("evidence") or [])
            if (not code) or e.get("code") == code
        ][:8]

    web_bits = []
    try:
        if code:
            web_bits = await performance_web.fetch_performance_snippets(
                code, name, concept=concept_name
            )
        if not web_bits:
            hits = await web_search.search_web(
                f"{name or code} {q}", limit=5
            )
            web_bits = [
                {"title": h.get("title"), "excerpt": h.get("snippet"), "url": h.get("url")}
                for h in hits
                if not h.get("error")
            ][:5]
    except Exception:  # noqa: BLE001
        web_bits = []

    answer = await chat_text(
        prompt["system"],
        fill_template(
            prompt["user_template"],
            concept_name=concept_name,
            code=code,
            name=name,
            relation=relation or "未知",
            evidence=_json.dumps(evidence, ensure_ascii=False),
            web=_json.dumps(web_bits, ensure_ascii=False),
            question=q,
        ),
        temperature=0.3,
    )
    return {"scope": "stock", "answer": (answer or "").strip(), "code": code, "name": name}
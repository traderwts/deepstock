from __future__ import annotations

import asyncio
import json
from typing import Any

from ..config import PROMPTS_DIR
from ..db import get_db
from ..llm.client import LLMError, chat_json, chat_text
from ..llm.templates import fill_template
from ..services import concept_store as store
from ..sources import search_shell


def _load(name: str) -> dict[str, Any]:
    return json.loads((PROMPTS_DIR / name).read_text(encoding="utf-8"))


def _clamp_weights(free_w: float, strict_w: float) -> tuple[float, float]:
    """路由器不敏感：两路权重都必须 > 0。"""
    try:
        free_w = float(free_w)
    except (TypeError, ValueError):
        free_w = 0.4
    try:
        strict_w = float(strict_w)
    except (TypeError, ValueError):
        strict_w = 0.6
    free_w = max(0.05, min(0.95, free_w))
    strict_w = max(0.05, min(0.95, strict_w))
    total = free_w + strict_w
    if total <= 0:
        return 0.4, 0.6
    return round(free_w / total, 3), round(strict_w / total, 3)


def _library_hint(question: str, concept_id: int | None = None) -> dict[str, Any]:
    with get_db() as conn:
        if concept_id:
            c = store.get_concept(conn, concept_id)
            if c:
                return {
                    "focus": {
                        "id": c["id"],
                        "name": c.get("canonical_name"),
                        "definition": (c.get("definition") or "")[:400],
                        "stocks": [
                            {
                                "code": s.get("code"),
                                "name": s.get("name"),
                                "relation": s.get("relation"),
                            }
                            for s in (c.get("stocks") or [])[:12]
                        ],
                        "evidence": [
                            {
                                "title": e.get("title"),
                                "published_at": e.get("published_at"),
                                "excerpt": (e.get("excerpt") or "")[:160],
                                "url": e.get("url"),
                                "hypothesis_or_fact": e.get("hypothesis_or_fact"),
                            }
                            for e in (c.get("evidence") or [])[:8]
                        ],
                    },
                    "related": [],
                }
        related = store.list_concepts(conn, q=question)[:5]
        slim = []
        for c in related:
            slim.append(
                {
                    "id": c["id"],
                    "name": c.get("canonical_name"),
                    "definition": (c.get("definition") or "")[:200],
                    "stock_count": c.get("stock_count"),
                    "status": c.get("status"),
                }
            )
        return {"focus": None, "related": slim}


async def route_question(
    question: str,
    *,
    concept_hint: str = "",
) -> dict[str, Any]:
    prompt = _load("route.json")
    try:
        data = await chat_json(
            prompt["system"],
            fill_template(
                prompt["user_template"],
                question=question,
                concept_hint=concept_hint or "无",
            ),
            temperature=0.1,
            thinking=False,
            timeout=45.0,
        )
    except (LLMError, TypeError, ValueError, json.JSONDecodeError):
        data = {}

    if not isinstance(data, dict):
        data = {}

    mode = str(data.get("mode") or "mixed").strip()
    if mode not in {"explain", "concept_stocks", "mixed"}:
        mode = "mixed"
    free_w, strict_w = _clamp_weights(
        data.get("free_weight", 0.4), data.get("strict_weight", 0.6)
    )
    # 安全网：概念股问法强制拉高 strict，但仍双开
    if mode == "concept_stocks" and strict_w < 0.6:
        free_w, strict_w = _clamp_weights(0.2, 0.8)
    if mode == "explain" and free_w < 0.55:
        free_w, strict_w = _clamp_weights(0.7, 0.3)

    # 产品已取消名单闸门：概念股问法仍标记 need_gate 供前端走完整求证，但不再暂停勾选
    need_gate = mode in {"concept_stocks", "mixed"}
    if mode == "explain":
        need_gate = False

    search_query = str(data.get("search_query") or "").strip() or question.strip()

    return {
        "mode": mode,
        "free_weight": free_w,
        "strict_weight": strict_w,
        "need_hypothesis_gate": need_gate,
        "search_query": search_query,
        "reason": str(data.get("reason") or "")[:200],
    }


async def run_free_path(
    question: str,
    *,
    materials: list[dict[str, Any]],
    library: dict[str, Any],
) -> str:
    prompt = _load("free_explain.json")
    hits = [
        {
            "kind": m.get("kind"),
            "title": m.get("title"),
            "source": m.get("source"),
            "excerpt": (m.get("excerpt") or "")[:280],
            "url": m.get("url"),
        }
        for m in materials
        if isinstance(m, dict) and not m.get("error")
    ][:12]
    try:
        text = await chat_text(
            prompt["system"],
            fill_template(
                prompt["user_template"],
                question=question,
                materials=json.dumps(hits, ensure_ascii=False),
                library=json.dumps(library, ensure_ascii=False),
            ),
            temperature=0.35,
            thinking=False,
            timeout=90.0,
        )
        return (text or "").strip()
    except LLMError as exc:
        return f"（无约束路暂不可用：{exc}）"


async def run_strict_light(
    question: str,
    *,
    mode: str,
    materials: list[dict[str, Any]],
    library: dict[str, Any],
) -> dict[str, Any]:
    """有约束轻路径：库内证据 + 外壳线索；完整三步流水线由闸门另启。"""
    prompt = _load("strict_draft.json")
    hits = [
        {
            "kind": m.get("kind"),
            "title": m.get("title"),
            "source": m.get("source"),
            "excerpt": (m.get("excerpt") or "")[:240],
            "url": m.get("url"),
            "stock_hints": True,
        }
        for m in materials
        if isinstance(m, dict) and not m.get("error")
    ][:12]
    try:
        data = await chat_json(
            prompt["system"],
            fill_template(
                prompt["user_template"],
                question=question,
                mode=mode,
                library=json.dumps(library, ensure_ascii=False),
                materials=json.dumps(hits, ensure_ascii=False),
            ),
            temperature=0.1,
            thinking=False,
            timeout=90.0,
        )
    except (LLMError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "library_hits": [],
            "rumored_stocks": [],
            "evidence_lines": [],
            "pending": ["有约束轻草稿失败，需走假说闸门"],
            "caveat": str(exc),
        }
    if not isinstance(data, dict):
        return {
            "library_hits": [],
            "rumored_stocks": [],
            "evidence_lines": [],
            "pending": ["有约束返回格式异常"],
            "caveat": "non_object_json",
        }
    # 全标假说保护
    for s in data.get("rumored_stocks") or []:
        if isinstance(s, dict):
            s["label"] = "舆情假说"
    return data


async def finalize_answer(
    question: str,
    *,
    mode: str,
    free_weight: float,
    strict_weight: float,
    free_draft: str,
    strict_draft: Any,
) -> str:
    prompt = _load("finalize.json")
    strict_text = (
        strict_draft
        if isinstance(strict_draft, str)
        else json.dumps(strict_draft, ensure_ascii=False)
    )
    try:
        text = await chat_text(
            prompt["system"],
            fill_template(
                prompt["user_template"],
                question=question,
                mode=mode,
                free_weight=free_weight,
                strict_weight=strict_weight,
                free_draft=free_draft or "（无）",
                strict_draft=strict_text or "（无）",
            ),
            temperature=0.15,
            thinking=False,
            timeout=90.0,
        )
        return (text or "").strip()
    except LLMError as exc:
        # 降级：不暴露过程，直接拼短结果
        if mode == "explain":
            return free_draft or f"暂无法终裁：{exc}"
        return (
            f"{free_draft}\n\n相关概念股（约束）：\n"
            f"{strict_text[:1200] if strict_text else '暂无'}"
        ).strip()


async def answer_question(
    question: str,
    *,
    concept_id: int | None = None,
) -> dict[str, Any]:
    """对话入口：默认双开 → 终裁短输出；概念股问法可触发假说闸门。"""
    q = (question or "").strip()
    if not q:
        raise ValueError("问题为空")

    library = _library_hint(q, concept_id)
    concept_hint = ""
    if library.get("focus"):
        concept_hint = json.dumps(library["focus"], ensure_ascii=False)[:800]
    elif library.get("related"):
        concept_hint = json.dumps(library["related"], ensure_ascii=False)[:800]

    route = await route_question(q, concept_hint=concept_hint)

    # 外壳材料供两路共用。若即将进假说闸门，只做轻量扩写+少量网页，避免与流水线重复重搜。
    if route.get("need_hypothesis_gate"):
        expand = await search_shell.expand_query(route.get("search_query") or q)
        materials = [
            {
                "kind": "web",
                "title": "查询扩写（轻量，假说）",
                "source": "search_shell",
                "excerpt": json.dumps(
                    {
                        "aliases": expand.get("aliases") or [],
                        "leader_hints": expand.get("leader_hints") or [],
                        "exclude_lookalikes": expand.get("exclude_lookalikes") or [],
                    },
                    ensure_ascii=False,
                ),
                "url": "",
                "hypothesis_or_fact": "hypothesis",
            }
        ]
        shell = {
            "materials": materials,
            "stock_hints": expand.get("leader_hints") or [],
            "stats": {
                "web": 0,
                "xiaozuowen": 0,
                "eastmoney_hints": 0,
                "stock_hints": len(expand.get("leader_hints") or []),
                "aliases": len(expand.get("aliases") or []),
                "light": True,
            },
        }
    else:
        shell = await search_shell.gather_hypothesis_materials(
            route.get("search_query") or q,
            include_jiuyan=False,
            max_web=10,
        )
        materials = [m for m in (shell.get("materials") or []) if isinstance(m, dict)]
        if shell.get("stock_hints"):
            materials.append(
                {
                    "kind": "web",
                    "title": "扩写龙头簇提示（舆情假说）",
                    "source": "search_shell",
                    "excerpt": json.dumps(
                        shell.get("stock_hints")[:12], ensure_ascii=False
                    ),
                    "url": "",
                    "hypothesis_or_fact": "hypothesis",
                }
            )

    free_task = run_free_path(q, materials=materials, library=library)
    strict_task = run_strict_light(
        q, mode=route["mode"], materials=materials, library=library
    )
    free_draft, strict_draft = await asyncio.gather(free_task, strict_task)

    answer = await finalize_answer(
        q,
        mode=route["mode"],
        free_weight=route["free_weight"],
        strict_weight=route["strict_weight"],
        free_draft=free_draft,
        strict_draft=strict_draft,
    )

    action = (
        "start_concept_search"
        if route.get("need_hypothesis_gate")
        else "answer_only"
    )

    return {
        "mode": route["mode"],
        "free_weight": route["free_weight"],
        "strict_weight": route["strict_weight"],
        "need_hypothesis_gate": bool(route.get("need_hypothesis_gate")),
        "action": action,
        "search_query": route.get("search_query") or q,
        "answer": answer,
        "route": route,
        "free_draft": free_draft,
        "strict_draft": strict_draft,
        "shell_stats": shell.get("stats") or {},
        "library": library,
    }


async def finalize_with_hypothesis(
    question: str,
    *,
    mode: str,
    free_weight: float,
    strict_weight: float,
    free_draft: str,
    hypothesis: dict[str, Any],
) -> str:
    """假说闸门到达后：用结构化假说替换有约束草稿再终裁。"""
    stocks = []
    for s in hypothesis.get("rumored_stocks") or hypothesis.get("intros") or []:
        if not isinstance(s, dict):
            continue
        stocks.append(
            {
                "code": s.get("code") or "",
                "name": s.get("name") or "",
                "note": s.get("chain_role") or s.get("why") or s.get("note") or "",
                "label": "舆情假说",
            }
        )
    evidence_lines = []
    for e in hypothesis.get("evidence") or []:
        if not isinstance(e, dict):
            continue
        evidence_lines.append(
            f"{e.get('title') or ''}｜{e.get('published_at') or ''}｜"
            f"{(e.get('excerpt') or '')[:80]}｜{e.get('url') or ''}"
        )
    strict = {
        "canonical_name": hypothesis.get("canonical_name"),
        "definition": hypothesis.get("one_liner") or hypothesis.get("definition"),
        "aliases": hypothesis.get("aliases") or [],
        "rumored_stocks": stocks,
        "evidence_lines": evidence_lines[:12],
        "pending": ["用户确认名单后进入公告与财报求证"],
        "caveat": "以下名单均为舆情假说，非正式关系",
        "search_shell": hypothesis.get("search_shell") or {},
    }
    return await finalize_answer(
        question,
        mode=mode or "concept_stocks",
        free_weight=free_weight,
        strict_weight=strict_weight,
        free_draft=free_draft,
        strict_draft=strict,
    )


async def finalize_with_materials(
    question: str,
    *,
    mode: str,
    free_weight: float,
    strict_weight: float,
    free_draft: str,
    result: dict[str, Any],
) -> str:
    """公告/财报求证结束后终裁。"""
    intros = result.get("intros") or []
    by_rel: dict[str, list[str]] = {}
    for s in intros:
        if not isinstance(s, dict):
            continue
        rel = s.get("relation") or s.get("label") or "待确认"
        label = f"{s.get('name') or ''}({s.get('code') or ''})".strip()
        by_rel.setdefault(str(rel), []).append(label)

    evidence_lines = []
    for block in (result.get("announcement_digest") or []) + (
        result.get("filing_digest") or []
    ):
        if not isinstance(block, dict):
            continue
        evidence_lines.append(
            f"{block.get('title') or block.get('name') or ''}｜"
            f"{block.get('published_at') or ''}｜"
            f"{(block.get('excerpt') or block.get('summary') or '')[:80]}｜"
            f"{block.get('url') or ''}"
        )

    strict = {
        "concept_id": result.get("concept_id"),
        "relations": by_rel,
        "evidence_lines": evidence_lines[:20],
        "pending": [],
        "caveat": "正式档仅在有证据时列出",
        "assistant_summary_truncated": (result.get("assistant_summary") or "")[:1500],
    }
    return await finalize_answer(
        question,
        mode=mode or "concept_stocks",
        free_weight=free_weight,
        strict_weight=strict_weight,
        free_draft=free_draft,
        strict_draft=strict,
    )

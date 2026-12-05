from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from ..config import PROMPTS_DIR
from ..llm.client import LLMError, chat_json
from ..llm.templates import fill_template
from . import eastmoney, jiuyan, web_search


def _load_expand_prompt() -> dict[str, Any]:
    return json.loads((PROMPTS_DIR / "query_expand.json").read_text(encoding="utf-8"))


def _fallback_expand(query: str) -> dict[str, Any]:
    q = query.strip()
    return {
        "canonical_guess": q,
        "aliases": [],
        "search_queries": [
            q,
            f"{q} 概念股",
            f"{q} 产业链 龙头",
            f"{q} 相关股票",
        ],
        "leader_hints": [],
        "exclude_lookalikes": [],
        "expand_error": "llm_unavailable",
    }


async def expand_query(query: str) -> dict[str, Any]:
    """检索前扩写：别名、多检索式、龙头簇提示。失败则退回原词变体。"""
    prompt = _load_expand_prompt()
    try:
        data = await chat_json(
            prompt["system"],
            fill_template(prompt["user_template"], query=query),
            temperature=0.2,
            thinking=False,
            timeout=60.0,
        )
    except (LLMError, TypeError, ValueError, json.JSONDecodeError):
        return _fallback_expand(query)

    if not isinstance(data, dict):
        return _fallback_expand(query)

    aliases = [a.strip() for a in (data.get("aliases") or []) if isinstance(a, str) and a.strip()]
    queries = [
        q.strip()
        for q in (data.get("search_queries") or [])
        if isinstance(q, str) and q.strip()
    ]
    if query.strip() and query.strip() not in queries:
        queries.insert(0, query.strip())
    for a in aliases[:5]:
        if a not in queries:
            queries.append(a)

    leaders: list[dict[str, Any]] = []
    for item in data.get("leader_hints") or []:
        if isinstance(item, str) and item.strip():
            leaders.append(
                {
                    "name": item.strip(),
                    "code": "",
                    "cluster": "",
                    "note": "扩写龙头簇提示",
                    "from": "leader_hint",
                    "label": "舆情假说",
                }
            )
            continue
        if not isinstance(item, dict):
            continue
        name = (item.get("name") or "").strip()
        if not name:
            continue
        leaders.append(
            {
                "name": name,
                "code": str(item.get("code") or "").strip(),
                "cluster": (item.get("cluster") or "").strip(),
                "note": (item.get("note") or "扩写龙头簇提示").strip(),
                "from": "leader_hint",
                "label": "舆情假说",
            }
        )

    excludes = [
        x.strip()
        for x in (data.get("exclude_lookalikes") or [])
        if isinstance(x, str) and x.strip()
    ]

    return {
        "canonical_guess": (data.get("canonical_guess") or query).strip(),
        "aliases": aliases,
        "search_queries": queries[:10],
        "leader_hints": leaders,
        "exclude_lookalikes": excludes,
    }


def _material_from_web(hit: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": hit.get("kind") or "web",
        "title": hit.get("title"),
        "url": hit.get("url"),
        "source": hit.get("source"),
        "excerpt": hit.get("snippet") or hit.get("excerpt"),
        "hypothesis_or_fact": "hypothesis",
        "query": hit.get("query") or "",
        "error": hit.get("error"),
        "concept_name": hit.get("concept_name"),
        "concept_code": hit.get("concept_code"),
    }


async def _jiuyan_related(query: str, aliases: list[str], *, limit: int = 6) -> list[dict[str, Any]]:
    arts = await jiuyan.fetch_hot_articles(limit=16)
    keys = [query.strip()] + [a for a in aliases if a]
    keys = [k for k in keys if k]
    related: list[dict[str, Any]] = []
    for a in arts:
        if not isinstance(a, dict) or a.get("error"):
            if isinstance(a, dict) and a.get("error"):
                related.append(
                    {
                        "kind": "xiaozuowen",
                        "title": a.get("title"),
                        "url": a.get("url"),
                        "source": a.get("source"),
                        "excerpt": a.get("excerpt"),
                        "hypothesis_or_fact": "hypothesis",
                        "error": True,
                    }
                )
            continue
        blob = f"{a.get('title') or ''} {a.get('excerpt') or ''}"
        if keys and not any(k in blob for k in keys):
            continue
        related.append(
            {
                "kind": "xiaozuowen",
                "title": a.get("title"),
                "url": a.get("url"),
                "source": a.get("source") or "韭研公社",
                "excerpt": a.get("excerpt"),
                "published_at": a.get("published_at"),
                "hypothesis_or_fact": "hypothesis",
            }
        )
        if len(related) >= limit:
            break
    # 一个都没匹配时，仍带回若干热门作弱线索（标假说）
    if not related:
        for a in arts[:3]:
            if not isinstance(a, dict) or a.get("error"):
                continue
            related.append(
                {
                    "kind": "xiaozuowen",
                    "title": a.get("title"),
                    "url": a.get("url"),
                    "source": a.get("source") or "韭研公社",
                    "excerpt": (a.get("excerpt") or "")[:280],
                    "published_at": a.get("published_at"),
                    "hypothesis_or_fact": "hypothesis",
                    "weak_match": True,
                }
            )
    return related


def _merge_stock_mentions(
    *groups: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for group in groups:
        for s in group:
            if not isinstance(s, dict):
                continue
            name = (s.get("name") or "").strip()
            code = str(s.get("code") or "").strip()
            key = code or name
            if not key or key in seen:
                continue
            seen.add(key)
            item = dict(s)
            item["label"] = "舆情假说"
            item.setdefault("from", "web")
            item.setdefault("code", code)
            item.setdefault("name", name)
            merged.append(item)
    return merged


async def gather_hypothesis_materials(
    query: str,
    *,
    include_jiuyan: bool = True,
    max_web: int = 24,
) -> dict[str, Any]:
    """加强搜索外壳：扩写 → 多源召回 → 粗提成分线索。全部 hypothesis。"""
    expand = await expand_query(query)
    queries = list(expand.get("search_queries") or [query])
    # 东财/同花顺语境补两条
    for extra in (
        f"{query} 东方财富 概念",
        f"{query} 同花顺 概念股",
    ):
        if extra not in queries:
            queries.append(extra)

    async def _no_jiuyan() -> list[dict[str, Any]]:
        return []

    web_task = web_search.search_web_multi(queries[:8], per_query=4, max_total=max_web)
    em_task = eastmoney.search_concept_hints(query, limit=8)
    jy_task = (
        _jiuyan_related(query, expand.get("aliases") or [], limit=6)
        if include_jiuyan
        else _no_jiuyan()
    )

    web_hits, em_hits, jy_hits = await asyncio.gather(web_task, em_task, jy_task)

    materials: list[dict[str, Any]] = []
    for hit in web_hits:
        materials.append(_material_from_web(hit if isinstance(hit, dict) else {}))
    for hit in em_hits:
        if isinstance(hit, dict):
            materials.append(_material_from_web(hit))
    for hit in jy_hits:
        if isinstance(hit, dict):
            materials.append(hit)

    # 摘句粗提股票名：龙头簇提示优先，网页粗提只作补充
    blob = "\n".join(
        f"{m.get('title') or ''} {m.get('excerpt') or ''}"
        for m in materials
        if isinstance(m, dict) and not m.get("error")
    )
    from ..services.stock_name_filter import COMPANY_SUFFIXES, filter_stock_dicts

    mentioned = web_search.guess_stock_mentions(blob)
    leaders = filter_stock_dicts(list(expand.get("leader_hints") or []))
    # 网页粗提里扔掉过短/过泛噪声（有后缀或已在龙头簇里的才更可信）
    leader_names = {(s.get("name") or "").strip() for s in leaders}
    bad_prefix = ("国内", "海外", "相关", "最新", "今年", "明年", "整体", "配套", "交换")
    cleaned_mentions: list[dict[str, Any]] = []
    for s in mentioned:
        name = (s.get("name") or "").strip()
        if not name or name.startswith(bad_prefix):
            continue
        if name in leader_names:
            cleaned_mentions.append(s)
            continue
        if any(name.endswith(suf) for suf in COMPANY_SUFFIXES):
            cleaned_mentions.append(s)
    stock_hints = filter_stock_dicts(_merge_stock_mentions(leaders, cleaned_mentions))
    # 本质杂质源：网页粗提且无 6 位代码 → 直接丢掉（「布局工业软件」这类）
    cleaned_hints: list[dict[str, Any]] = []
    for s in stock_hints:
        code = re.sub(r"\D", "", str(s.get("code") or ""))
        from_web = (s.get("from") in {"web", "webpage"}) or (s.get("note") == "网页提及")
        if from_web and len(code) != 6:
            continue
        cleaned_hints.append(s)
    stock_hints = cleaned_hints

    return {
        "expand": expand,
        "materials": materials,
        "stock_hints": stock_hints,
        "search_queries_used": queries[:8],
        "materials_errors": [m for m in materials if isinstance(m, dict) and m.get("error")],
        "stats": {
            "web": sum(1 for m in materials if m.get("kind") == "web" and not m.get("error")),
            "xiaozuowen": sum(
                1 for m in materials if m.get("kind") == "xiaozuowen" and not m.get("error")
            ),
            "eastmoney_hints": sum(
                1 for m in em_hits if isinstance(m, dict) and not m.get("error")
            ),
            "stock_hints": len(stock_hints),
            "aliases": len(expand.get("aliases") or []),
        },
    }

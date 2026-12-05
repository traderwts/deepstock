from __future__ import annotations

import json
from typing import Any

import asyncio

from .chain_understand import understand_chain
from .intros import write_stock_intros
from .progress import pulse_thinking, set_progress


async def build_hypothesis(
    query: str,
    *,
    include_jiuyan: bool = True,
    run_id: int | None = None,
) -> dict[str, Any]:
    """假说层：搜索外壳多源召回 → LLM 分层理解 → 个股介绍草稿。"""
    if run_id is not None:
        set_progress(
            run_id,
            stage="search_shell",
            message="搜索外壳：别名扩写 + 多源召回（网页/小作文/东财线索）",
            progress=6,
            progress_label="搜索外壳",
            status="running",
        )

    stop = asyncio.Event()
    pulser: asyncio.Task | None = None
    if run_id is not None:
        pulser = asyncio.create_task(pulse_thinking(run_id, stop))

    try:
        try:
            chain = await understand_chain(query, include_jiuyan=include_jiuyan)
        except Exception as exc:  # noqa: BLE001
            # 保证 UI 能看到真实失败点；属性错误多来自 LLM 非对象字段
            raise RuntimeError(f"分层理解失败: {type(exc).__name__}: {exc}") from exc
    finally:
        stop.set()
        if pulser is not None:
            try:
                await pulser
            except Exception:  # noqa: BLE001
                pass

    if run_id is not None:
        set_progress(
            run_id,
            stage="intros",
            message="撰写个股介绍：链上角色 + 营收占比",
            progress=72,
            progress_label="L5 个股介绍",
            status="running",
        )

    materials: list[dict[str, Any]] = list(chain.get("web_materials") or [])

    rumored = [s for s in (chain.get("rumored_stocks") or []) if isinstance(s, dict)]
    for s in rumored:
        s["label"] = "舆情假说"
        s["from"] = s.get("from") or "knowledge"

    evidence = []
    for m in materials:
        if not isinstance(m, dict):
            continue
        if m.get("error"):
            continue
        evidence.append(
            {
                "kind": m.get("kind") or "web",
                "title": m.get("title") or "",
                "source": m.get("source") or "",
                "url": m.get("url") or "",
                "published_at": m.get("published_at"),
                "excerpt": (m.get("excerpt") or "")[:500],
                "supports": True,
                "hypothesis_or_fact": "hypothesis",
            }
        )

    # 相关主题也作为别名候选，便于后续合并「国产算力/国产替代」等
    aliases = [a for a in (chain.get("aliases") or []) if isinstance(a, str)]
    for t in chain.get("related_themes") or []:
        if not isinstance(t, dict):
            if isinstance(t, str) and t.strip():
                name = t.strip()
            else:
                continue
        else:
            name = (t.get("name") or "").strip()
        if name and name not in aliases and name != chain.get("canonical_name"):
            aliases.append(name)

    intros = await write_stock_intros(
        concept_name=chain["canonical_name"],
        definition=chain.get("chain_narrative") or chain.get("one_liner") or "",
        chain_narrative=chain.get("chain_narrative") or "",
        stocks=rumored,
        materials=evidence,
        phase="hypothesis",
    )

    related_lines = []
    for t in chain.get("related_themes") or []:
        if isinstance(t, dict):
            related_lines.append(
                f"- {t.get('name')}（{t.get('relation') or '相关'}）：{t.get('note') or ''}"
            )
        elif isinstance(t, str) and t.strip():
            related_lines.append(f"- {t.strip()}（相关）")

    assistant = chain.get("assistant_chain") or ""
    if related_lines and "相关主题" not in assistant:
        assistant += "\n\n### 相关主题簇\n" + "\n".join(related_lines)
    qlist = chain.get("questions_to_verify") or []
    if qlist:
        assistant += "\n\n### L6 待验证问题\n" + "\n".join(f"- {q}" for q in qlist)
    assistant += (
        f"\n\n---\n下面是 **L5 公司映射**共 {len(intros)} 只候选的介绍草稿"
        "（链上角色必写；营收占比无年报依据会标明缺数据）。"
        "勾选后进入公告收窄与财报求证。"
    )

    return {
        "canonical_name": chain["canonical_name"],
        "definition": chain.get("one_liner") or chain.get("chain_narrative") or "",
        "one_liner": chain.get("one_liner") or "",
        "chain_narrative": chain.get("chain_narrative") or "",
        "aliases": aliases,
        "related_themes": chain.get("related_themes") or [],
        "search_keywords": chain.get("search_keywords") or [query],
        "filing_focus": chain.get("filing_focus") or [],
        "questions_to_verify": qlist,
        "layers": chain.get("layers") or {},
        "rumored_stocks": rumored,
        "chain": chain.get("chain") or [],
        "evidence": evidence,
        "intros": intros,
        "assistant_summary": assistant,
        "search_shell": chain.get("search_shell") or {},
        "materials_errors": [
            m for m in materials if isinstance(m, dict) and m.get("error")
        ],
        "tag": "分层透彻理解（舆情假说）",
    }
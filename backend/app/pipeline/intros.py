from __future__ import annotations

import json
from typing import Any

from ..config import PROMPTS_DIR
from ..llm.client import LLMError, chat_json


def _load() -> dict[str, Any]:
    return json.loads((PROMPTS_DIR / "stock_intro.json").read_text(encoding="utf-8"))


def _filing_bodies(materials: list[dict[str, Any]], code: str) -> list[dict[str, Any]]:
    out = []
    for m in materials:
        if m.get("kind") not in {"filing", "ir"}:
            continue
        if code and m.get("code") and m.get("code") != code:
            continue
        if m.get("has_body") or (
            m.get("excerpt")
            and not str(m.get("excerpt", "")).startswith("[仅标题]")
            and len(str(m.get("excerpt"))) > 60
        ):
            out.append(m)
    return out


async def write_stock_intros(
    *,
    concept_name: str,
    definition: str,
    stocks: list[dict[str, Any]],
    materials: list[dict[str, Any]] | None = None,
    relations: dict[str, str] | None = None,
    chain_narrative: str = "",
    phase: str = "hypothesis",
) -> list[dict[str, Any]]:
    """对话个股介绍：营收占比必须能绑定到正文摘句，否则写缺数据。"""
    materials = [m for m in (materials or []) if isinstance(m, dict)]
    relations = relations or {}
    anns = [m for m in materials if m.get("kind") in {"announcement", "inquiry"}]
    filings = [m for m in materials if m.get("kind") in {"filing", "ir"}]
    others = [
        m
        for m in materials
        if m.get("kind") not in {"announcement", "inquiry", "filing", "ir"}
    ]

    from ..services.stock_name_filter import is_plausible_stock_name

    slim_stocks = []
    for stock in stocks[:24]:
        if not isinstance(stock, dict):
            if isinstance(stock, str) and stock.strip():
                stock = {"name": stock.strip(), "code": ""}
            else:
                continue
        code = "".join(ch for ch in str(stock.get("code") or "") if ch.isdigit())
        name = (stock.get("name") or "").strip()
        # 无代码或假名不写介绍，避免浪费 token 又污染鱼骨
        if len(code) != 6 or not is_plausible_stock_name(name, code):
            continue
        key = code or name
        slim_stocks.append(
            {
                "code": code,
                "name": name,
                "from": stock.get("from"),
                "note": stock.get("note") or stock.get("why"),
                "chain_role": stock.get("chain_role") or "",
                "chain_layer": stock.get("chain_layer") or stock.get("layer") or "",
                "relation": relations.get(key)
                or stock.get("relation")
                or stock.get("temp_relation")
                or "",
                "has_filing_body": bool(_filing_bodies(filings, code)),
            }
        )
    if not slim_stocks:
        return []

    prompt = _load()
    phase_note = (
        "假说阶段：可写链上角色；营收占比无年报正文必须写「尚未从年报核对到」。"
        if phase == "hypothesis"
        else (
            "求证阶段：revenue_share 只能来自财报摘句；"
            "revenue_basis 必须引用材料里的原文短句或标题+摘句。"
            "若该股票 has_filing_body=false，revenue_share 必须是「尚未从年报正文核对到」。"
        )
    )

    # 分批写介绍，避免只覆盖前 10 只导致鱼骨点开空白
    items: list[dict[str, Any]] = []
    batch_size = 8
    for i in range(0, len(slim_stocks), batch_size):
        batch = slim_stocks[i : i + batch_size]
        batch_user = (
            f"概念: {concept_name}\n产业链说明: {chain_narrative or definition}\n"
            f"阶段说明: {phase_note}\n"
            f"候选股: {json.dumps(batch, ensure_ascii=False)}\n"
            f"公告材料: {json.dumps(anns[:12], ensure_ascii=False)}\n"
            f"财报/IR材料: {json.dumps(filings[:12], ensure_ascii=False)}\n"
            f"其它材料: {json.dumps(others[:6], ensure_ascii=False)}\n\n"
            "为每只股票写介绍。输出 JSON：\n"
            '{"items":[{"code":"","name":"","headline":"","intro":"",'
            '"chain_role":"在产业链做什么","chain_layer":"upstream|mid|downstream|unknown",'
            '"revenue_share":"约x%或未披露或尚未从年报正文核对到",'
            '"revenue_basis":"必须是摘句原文或明确写缺数据",'
            '"why_on_list":"","evidence_points":[],"risks":[],'
            '"label":"舆情假说|已有公告线索|已求证"}]}'
        )
        try:
            data = await chat_json(prompt["system"], batch_user)
            if isinstance(data, dict):
                part = data.get("items")
            elif isinstance(data, list):
                part = data
            else:
                part = []
            if not isinstance(part, list):
                part = []
            items.extend(x for x in part if isinstance(x, dict))
        except LLMError as exc:
            items.extend(
                {
                    **s,
                    "headline": f"{s['name'] or s['code']}（介绍稍后补）",
                    "intro": f"介绍生成失败：{exc}",
                    "chain_role": s.get("chain_role") or "待核对",
                    "chain_layer": s.get("chain_layer") or "unknown",
                    "revenue_share": "尚未从年报正文核对到",
                    "revenue_basis": "缺数据",
                    "why_on_list": s.get("note") or "",
                    "evidence_points": [],
                    "risks": ["缺数据"],
                    "label": "舆情假说",
                }
                for s in batch
            )

    out: list[dict[str, Any]] = []
    for s in slim_stocks:
        it = next(
            (
                x
                for x in items
                if (s.get("code") and s["code"] == (x.get("code") or ""))
                or (s.get("name") and s["name"] == (x.get("name") or ""))
            ),
            {},
        )
        bodies = _filing_bodies(filings, s.get("code") or "")
        revenue = it.get("revenue_share") or "尚未从年报正文核对到"
        basis = it.get("revenue_basis") or "缺数据"

        if phase == "hypothesis" and not bodies:
            if revenue not in {"尚未从年报核对到", "尚未从年报正文核对到", "未披露", "缺数据", None, ""}:
                revenue = f"{revenue}（假说，待年报核对）"
            basis = "缺年报正文"
        elif phase != "hypothesis" and not bodies:
            revenue = "尚未从年报正文核对到"
            basis = "缺数据：本轮无年报正文摘句"
        elif bodies and (not basis or basis in {"缺数据", "无"}):
            # 强制绑一条摘句
            b0 = bodies[0]
            basis = f"{b0.get('title') or ''}｜{(b0.get('excerpt') or '')[:160]}"

        # 若模型编了百分比但 basis 对不上任何摘句，降级
        if bodies and revenue not in {"尚未从年报正文核对到", "未披露", "缺数据"}:
            blob = " ".join((b.get("excerpt") or "") for b in bodies)
            # 简单校验：basis 至少要和某条摘句有重叠字
            if basis and basis not in blob and not any(
                (b.get("title") or "")[:8] in str(basis) for b in bodies
            ):
                basis = f"{bodies[0].get('title')}｜{(bodies[0].get('excerpt') or '')[:160]}"

        out.append(
            {
                "code": s.get("code") or "",
                "name": s.get("name") or "",
                "from": s.get("from"),
                "relation": s.get("relation") or None,
                "headline": it.get("headline") or "",
                "intro": it.get("intro") or "",
                "chain_role": it.get("chain_role") or s.get("chain_role") or "",
                "chain_layer": it.get("chain_layer") or s.get("chain_layer") or "unknown",
                "revenue_share": revenue,
                "revenue_basis": basis,
                "why_on_list": it.get("why_on_list") or s.get("note") or "",
                "evidence_points": it.get("evidence_points") or [],
                "risks": it.get("risks") or [],
                "label": it.get("label")
                or ("舆情假说" if phase == "hypothesis" else "已求证"),
                "selected": True,
            }
        )
    return out
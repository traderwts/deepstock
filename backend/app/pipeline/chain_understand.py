from __future__ import annotations

import json
from typing import Any

from ..config import PROMPTS_DIR
from ..llm.client import LLMError, chat_json
from ..llm.templates import fill_template
from ..sources import search_shell


def _load() -> dict[str, Any]:
    return json.loads((PROMPTS_DIR / "chain_understand.json").read_text(encoding="utf-8"))


def _as_dict_list(raw: Any) -> list[dict[str, Any]]:
    """LLM 偶发把对象数组吐成纯字符串；统一洗成 dict。"""
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if isinstance(item, dict):
            out.append(item)
        elif isinstance(item, str) and item.strip():
            out.append({"name": item.strip()})
    return out


def _merge_candidates(
    primary: list[dict[str, Any]],
    hints: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """召回扩写：把搜索外壳龙头簇提示补进名单，仍标舆情假说。"""
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in primary + hints:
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
        item["from"] = item.get("from") or "knowledge"
        item.setdefault("code", code)
        item.setdefault("name", name)
        item.setdefault("chain_role", item.get("note") or "")
        if item.get("cluster") and not item.get("why"):
            item["why"] = f"龙头簇提示：{item['cluster']}"
        merged.append(item)
    return merged


async def understand_chain(
    query: str,
    *,
    include_jiuyan: bool = True,
) -> dict[str, Any]:
    """任意概念：先走加强搜索外壳，再分层透彻理解（L1–L6）。"""
    shell = await search_shell.gather_hypothesis_materials(
        query, include_jiuyan=include_jiuyan
    )
    materials = [m for m in (shell.get("materials") or []) if isinstance(m, dict)]
    expand = shell.get("expand") or {}
    stock_hints = [s for s in (shell.get("stock_hints") or []) if isinstance(s, dict)]

    # 给模型的材料包：网页/小作文摘句 + 扩写摘要（便于补全漏票）
    materials_for_llm = {
        "expand": {
            "canonical_guess": expand.get("canonical_guess"),
            "aliases": expand.get("aliases") or [],
            "leader_hints": expand.get("leader_hints") or [],
            "exclude_lookalikes": expand.get("exclude_lookalikes") or [],
            "search_queries_used": shell.get("search_queries_used") or [],
        },
        "hits": [
            {
                "kind": m.get("kind"),
                "title": m.get("title"),
                "source": m.get("source"),
                "url": m.get("url"),
                "excerpt": (m.get("excerpt") or "")[:360],
            }
            for m in materials
            if not m.get("error")
        ][:18],
        "stock_hints": stock_hints[:20],
        "stats": shell.get("stats") or {},
    }

    prompt = _load()
    try:
        data = await chat_json(
            prompt["system"],
            fill_template(
                prompt["user_template"],
                query=query,
                materials=json.dumps(materials_for_llm, ensure_ascii=False),
            ),
            thinking=True,
            timeout=180.0,
        )
    except (LLMError, json.JSONDecodeError, TypeError, ValueError) as exc:
        data = {
            "canonical_name": query.strip(),
            "one_liner": f"分层理解失败：{exc}",
            "chain_narrative": "",
            "aliases": list(expand.get("aliases") or []),
            "related_themes": [],
            "search_keywords": list(expand.get("search_queries") or [query]),
            "chain": [],
            "candidate_stocks": [],
            "layers": {},
            "assistant_layers_markdown": f"暂时无法完成分层分析：{exc}",
            "llm_error": str(exc),
        }

    # 模型偶发返回字符串/数组，必须先收成 dict 再 .get
    if not isinstance(data, dict):
        data = {
            "canonical_name": query.strip(),
            "one_liner": "分层结果格式异常，已降级",
            "chain_narrative": "",
            "aliases": list(expand.get("aliases") or []),
            "related_themes": [],
            "search_keywords": list(expand.get("search_queries") or [query]),
            "chain": [],
            "candidate_stocks": [],
            "layers": {},
            "assistant_layers_markdown": (
                f"模型返回了非对象 JSON（{type(data).__name__}），请重试。"
            ),
            "llm_error": "non_object_json",
        }

    layers_raw = data.get("layers")
    layers = layers_raw if isinstance(layers_raw, dict) else {}

    from ..services.stock_name_filter import filter_stock_dicts, is_plausible_stock_name

    stocks = _as_dict_list(data.get("candidate_stocks"))
    if not stocks:
        stocks = _as_dict_list(layers.get("L5_companies"))
    stocks = filter_stock_dicts(_merge_candidates(stocks, stock_hints))
    # 只保留：有 6 位代码，或龙头簇短名（后面 cninfo 再补码）；句子碎片直接丢掉
    kept: list[dict[str, Any]] = []
    for s in stocks:
        name = (s.get("name") or "").strip()
        code = "".join(ch for ch in str(s.get("code") or "") if ch.isdigit())
        if not is_plausible_stock_name(name, code):
            continue
        if len(code) == 6:
            kept.append(s)
            continue
        # 无代码：仅接受较短、像公司简称的龙头提示
        if len(name) <= 4 and s.get("from") in {"leader_hint", "knowledge", ""}:
            kept.append(s)
    stocks = kept
    for s in stocks:
        s["label"] = "舆情假说"
        s["from"] = s.get("from") or "knowledge"
        if s.get("chain_layer") and not s.get("layer"):
            s["layer"] = s["chain_layer"]
        s.setdefault("code", "")
        s.setdefault("chain_role", "")

    keywords = [k for k in (data.get("search_keywords") or []) if isinstance(k, str) and k]
    for q in expand.get("search_queries") or []:
        if isinstance(q, str) and q and q not in keywords:
            keywords.append(q)
    l6 = layers.get("L6_checklist") if isinstance(layers.get("L6_checklist"), dict) else {}
    for k in l6.get("announcement_keywords") or []:
        if isinstance(k, str) and k and k not in keywords:
            keywords.append(k)

    chain = _as_dict_list(data.get("chain"))
    if not chain:
        l3 = layers.get("L3_chain") if isinstance(layers.get("L3_chain"), dict) else {}
        nodes = _as_dict_list(l3.get("nodes"))
        chain = [
            {"name": n.get("name"), "layer": n.get("layer"), "what": n.get("what")}
            for n in nodes
            if n.get("name")
        ]

    related = _as_dict_list(data.get("related_themes"))
    l1 = layers.get("L1_semantics") if isinstance(layers.get("L1_semantics"), dict) else {}
    for t in _as_dict_list(l1.get("related_themes")):
        if not any(x.get("name") == t.get("name") for x in related):
            related.append(t)

    aliases = [a for a in (data.get("aliases") or []) if isinstance(a, str)]
    for a in expand.get("aliases") or []:
        if isinstance(a, str) and a and a not in aliases:
            aliases.append(a)
    for t in related:
        name = (t.get("name") or "").strip()
        if name and name not in aliases and name != data.get("canonical_name"):
            aliases.append(name)

    assistant = data.get("assistant_layers_markdown") or _fallback_layers_md(
        data, layers, related, stocks
    )
    stats = shell.get("stats") or {}
    assistant += (
        f"\n\n### 搜索外壳\n"
        f"扩写别名 {stats.get('aliases', 0)} 个；"
        f"网页 {stats.get('web', 0)} / 小作文 {stats.get('xiaozuowen', 0)} / "
        f"东财线索 {stats.get('eastmoney_hints', 0)}；"
        f"成分线索 {stats.get('stock_hints', 0)} 条（均舆情假说）。"
    )

    return {
        "canonical_name": (data.get("canonical_name") or expand.get("canonical_guess") or query).strip(),
        "one_liner": data.get("one_liner") or "",
        "chain_narrative": data.get("chain_narrative") or "",
        "definition": data.get("one_liner") or data.get("chain_narrative") or "",
        "aliases": aliases,
        "related_themes": related,
        "search_keywords": keywords or [query],
        "filing_focus": l6.get("filing_focus") or [],
        "questions_to_verify": l6.get("questions_to_verify") or [],
        "layers": layers,
        "chain": chain,
        "rumored_stocks": stocks,
        "web_materials": materials,
        "materials_errors": [m for m in materials if m.get("error")],
        "search_shell": {
            "expand": expand,
            "stats": stats,
            "search_queries_used": shell.get("search_queries_used") or [],
        },
        "assistant_chain": assistant,
        "tag": "分层透彻理解（假说）",
    }


def _fallback_layers_md(
    data: dict[str, Any],
    layers: dict[str, Any],
    related: list[dict[str, Any]],
    stocks: list[dict[str, Any]],
) -> str:
    name = data.get("canonical_name") or "该主题"
    parts = [f"## 分层理解：**{name}**", data.get("one_liner") or ""]

    def _layer(key: str) -> dict[str, Any]:
        raw = layers.get(key)
        return raw if isinstance(raw, dict) else {}

    l1 = _layer("L1_semantics")
    if l1:
        parts.append("### L1 主题语义")
        parts.append(l1.get("meaning") or "")
        parts.append(f"边界：{l1.get('boundary') or '—'}")
    if related:
        parts.append("相关主题簇：")
        for t in related:
            if isinstance(t, dict):
                parts.append(
                    f"- {t.get('name')}（{t.get('relation') or '相关'}）：{t.get('note') or ''}"
                )
            elif isinstance(t, str) and t.strip():
                parts.append(f"- {t.strip()}（相关）")
    l2 = _layer("L2_demand")
    if l2:
        parts.append("### L2 需求与催化")
        parts.append(f"需求：{l2.get('demand') or '—'}；付钱方：{l2.get('payers') or '—'}")
    l3 = _layer("L3_chain")
    if l3:
        parts.append("### L3 产业链结构")
        parts.append(l3.get("logic") or data.get("chain_narrative") or "")
        for n in l3.get("nodes") or []:
            if isinstance(n, dict):
                parts.append(
                    f"- {n.get('layer')} · {n.get('name')}：{n.get('what') or ''}"
                )
            elif isinstance(n, str) and n.strip():
                parts.append(f"- {n.strip()}")
    l4 = _layer("L4_landscape")
    if l4:
        parts.append("### L4 竞争格局")
        parts.append(l4.get("summary") or "")
    parts.append(f"### L5 公司映射（{len(stocks)} 只候选，假说）")
    parts.append("确认名单后进入 L6：公告关键词 + 财报科目核对（营收占比禁止编造）。")
    return "\n\n".join([p for p in parts if p])

"""把一轮搜索的完整结果写入概念广场（结论/链/成分股/个股介绍）。"""

from __future__ import annotations

import json
import re
from typing import Any

from ..db import utcnow
from . import concept_store as store


def _code6(raw: Any) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    return digits if len(digits) == 6 else ""


def _stock_iter(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """合并假说/公告/财报/介绍里的成分股，按 code 去重，介绍优先。"""
    by_code: dict[str, dict[str, Any]] = {}

    def put(s: dict[str, Any], *, prefer_intro: bool = False) -> None:
        if not isinstance(s, dict):
            return
        code = _code6(s.get("code"))
        name = (s.get("name") or "").strip()
        if not code:
            return
        cur = by_code.get(code) or {"code": code, "name": name}
        if name:
            cur["name"] = name
        layer = s.get("chain_layer") or s.get("layer")
        if layer:
            cur["chain_layer"] = layer
        rel = s.get("relation") or s.get("temp_relation")
        if rel:
            # 更强关系覆盖
            from ..config import RELATIONS_RANK

            old = cur.get("relation") or "纯市场传说"
            if RELATIONS_RANK.get(rel, 0) >= RELATIONS_RANK.get(old, 0):
                cur["relation"] = rel
        elif "relation" not in cur:
            cur["relation"] = "纯市场传说"
        if prefer_intro or s.get("headline") or s.get("intro") or s.get("evidence_points"):
            cur["intro"] = {
                k: s.get(k)
                for k in (
                    "headline",
                    "intro",
                    "chain_role",
                    "chain_layer",
                    "revenue_share",
                    "revenue_basis",
                    "why_on_list",
                    "evidence_points",
                    "risks",
                    "label",
                )
            }
            if layer:
                cur["intro"]["chain_layer"] = layer
        by_code[code] = cur

    hypo = payload.get("hypothesis") if isinstance(payload.get("hypothesis"), dict) else {}
    for s in hypo.get("rumored_stocks") or hypo.get("intros") or []:
        put(s if isinstance(s, dict) else {})
    for s in payload.get("intros") or []:
        put(s if isinstance(s, dict) else {}, prefer_intro=True)

    # digests 里也可能带票
    for dig in (payload.get("announcement_digest") or []) + (payload.get("filing_digest") or []):
        if isinstance(dig, dict):
            put(dig)

    return list(by_code.values())


def persist_search_result_to_plaza(
    conn,
    concept_id: int,
    payload: dict[str, Any],
    *,
    conclusion: str | None = None,
) -> dict[str, Any]:
    """
    搜索结果全量录入广场：
    - 结论（用户可见，不另做严谨改写）
    - 定义 / 产业链节点
    - 全部成分股关系 + 个股介绍
    """
    if not concept_id or not isinstance(payload, dict):
        return {"ok": False, "reason": "bad_args"}

    hypo = payload.get("hypothesis") if isinstance(payload.get("hypothesis"), dict) else {}
    text = (conclusion or payload.get("assistant_summary") or "").strip()
    if text:
        store.set_conclusion(conn, concept_id, text)

    definition = (hypo.get("definition") or hypo.get("one_liner") or hypo.get("chain_narrative") or "").strip()
    if definition:
        conn.execute(
            "UPDATE concepts SET definition=?, updated_at=? WHERE id=?",
            (definition[:2000], utcnow(), concept_id),
        )

    chain = hypo.get("chain") or []
    if isinstance(chain, list) and chain:
        nodes = []
        for i, n in enumerate(chain):
            if not isinstance(n, dict) or not n.get("name"):
                continue
            layer = n.get("layer") or n.get("chain_layer") or "mid"
            nodes.append({"name": n["name"], "layer": layer, "sort": n.get("sort", i)})
        if nodes:
            store.replace_chain(conn, concept_id, nodes)

    aliases = hypo.get("aliases") or []
    for a in aliases:
        if isinstance(a, str) and a.strip():
            conn.execute(
                "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
                (concept_id, a.strip(), "search"),
            )

    stocks = _stock_iter(payload)
    written = 0
    intros = 0
    for s in stocks:
        store.upsert_stock_relation(
            conn,
            concept_id,
            s["code"],
            s.get("name") or s["code"],
            s.get("relation") or "纯市场传说",
            s.get("chain_layer"),
            allow_downgrade=True,
        )
        written += 1
        intro = s.get("intro")
        if isinstance(intro, dict) and any(intro.get(k) for k in ("headline", "intro", "evidence_points", "chain_role")):
            store.save_stock_intro(conn, concept_id, s["code"], intro)
            intros += 1

    conn.execute(
        "UPDATE concepts SET status=?, updated_at=? WHERE id=?",
        ("official", utcnow(), concept_id),
    )
    return {"ok": True, "stocks": written, "intros": intros, "conclusion": bool(text)}


def rebuild_plaza_from_search_runs(conn) -> dict[str, Any]:
    """用已完成的 search_runs.result_json 重录概念广场。"""
    rows = conn.execute(
        """SELECT id, concept_id, result_json FROM search_runs
           WHERE status='done' AND concept_id IS NOT NULL
             AND result_json IS NOT NULL AND result_json != ''
           ORDER BY id ASC"""
    ).fetchall()
    # 同一概念保留最新一轮
    latest: dict[int, Any] = {}
    for r in rows:
        latest[int(r["concept_id"])] = r

    stats = {"concepts": 0, "stocks": 0, "intros": 0, "skipped": 0}
    for cid, r in latest.items():
        try:
            payload = json.loads(r["result_json"])
        except json.JSONDecodeError:
            stats["skipped"] += 1
            continue
        if not isinstance(payload, dict):
            stats["skipped"] += 1
            continue
        out = persist_search_result_to_plaza(conn, cid, payload)
        if out.get("ok"):
            stats["concepts"] += 1
            stats["stocks"] += int(out.get("stocks") or 0)
            stats["intros"] += int(out.get("intros") or 0)
        else:
            stats["skipped"] += 1
    return stats

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db import rows_to_list, utcnow
from ..llm.alias_merge import judge_alias_merge
from . import concept_store as store


async def resolve_on_ingest(
    conn: sqlite3.Connection,
    *,
    new_name: str,
    new_definition: str,
    new_aliases: list[str],
    new_stocks: list[dict[str, str]],
    source: str,
) -> dict[str, Any]:
    """入库前 LLM 别名合并判断。高把握自动合并；否则 pending 或新建。"""
    existing = store.existing_concepts_for_merge(conn)
    judgment = await judge_alias_merge(
        new_name=new_name,
        new_definition=new_definition,
        new_aliases=new_aliases,
        new_stocks=new_stocks,
        existing_concepts=existing,
    )
    decision = judgment["decision"]

    if decision == "merge":
        target_id = judgment.get("target_concept_id")
        target_name = judgment.get("target_canonical_name")
        if not target_id and target_name:
            row = conn.execute(
                "SELECT id FROM concepts WHERE canonical_name=?", (target_name,)
            ).fetchone()
            target_id = row["id"] if row else None
        if not target_id:
            # 找不到目标则当新概念
            decision = "new"
        else:
            # 把新名作为别名挂到目标；若已有同名临时概念则迁过去
            dup = conn.execute(
                "SELECT id FROM concepts WHERE canonical_name=?", (new_name,)
            ).fetchone()
            if dup and dup["id"] != target_id:
                merge_concepts(
                    conn,
                    from_id=dup["id"],
                    to_id=int(target_id),
                    decided_by="llm",
                    reason=judgment.get("reason") or "",
                )
            else:
                conn.execute(
                    "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
                    (int(target_id), new_name, source),
                )
                for a in new_aliases:
                    conn.execute(
                        "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
                        (int(target_id), a, source),
                    )
            return {
                "action": "merged",
                "concept_id": int(target_id),
                "judgment": judgment,
                "undo_hint": True,
            }

    if decision == "pending":
        # 先建/取新概念，再写 pending_merges
        row = conn.execute(
            "SELECT id FROM concepts WHERE canonical_name=?", (new_name,)
        ).fetchone()
        if row:
            cid = row["id"]
        else:
            cid = store.create_concept(
                conn,
                canonical_name=new_name,
                definition=new_definition,
                source=source,
                status="pending_verify",
                aliases=new_aliases,
            )
        target_id = judgment.get("target_concept_id")
        if not target_id and judgment.get("target_canonical_name"):
            t = conn.execute(
                "SELECT id FROM concepts WHERE canonical_name=?",
                (judgment["target_canonical_name"],),
            ).fetchone()
            target_id = t["id"] if t else None
        if target_id and int(target_id) != int(cid):
            conn.execute(
                """INSERT INTO pending_merges(a_id, b_id, llm_reason, confidence, status, created_at)
                   VALUES(?,?,?,?,?,?)""",
                (
                    int(cid),
                    int(target_id),
                    judgment.get("reason") or "",
                    float(judgment.get("confidence") or 0),
                    "pending",
                    utcnow(),
                ),
            )
        return {"action": "pending", "concept_id": int(cid), "judgment": judgment}

    # new
    row = conn.execute(
        "SELECT id FROM concepts WHERE canonical_name=?", (new_name,)
    ).fetchone()
    if row:
        cid = row["id"]
        conn.execute(
            "UPDATE concepts SET definition=?, updated_at=? WHERE id=?",
            (new_definition or "", utcnow(), cid),
        )
    else:
        cid = store.create_concept(
            conn,
            canonical_name=new_name,
            definition=new_definition,
            source=source,
            status="pending_verify",
            aliases=new_aliases,
        )
    return {"action": "created", "concept_id": int(cid), "judgment": judgment}


def merge_concepts(
    conn: sqlite3.Connection,
    *,
    from_id: int,
    to_id: int,
    decided_by: str,
    reason: str,
) -> None:
    if from_id == to_id:
        return
    snap = {
        "from": store.get_concept(conn, from_id),
        "to_before": {"id": to_id},
    }
    # 迁别名
    from_name = conn.execute(
        "SELECT canonical_name FROM concepts WHERE id=?", (from_id,)
    ).fetchone()
    if from_name:
        conn.execute(
            "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
            (to_id, from_name["canonical_name"], "merge"),
        )
    for a in conn.execute(
        "SELECT alias, source FROM concept_aliases WHERE concept_id=?", (from_id,)
    ).fetchall():
        conn.execute(
            "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
            (to_id, a["alias"], a["source"]),
        )
    # 迁股票边（取更强关系）
    for s in conn.execute(
        "SELECT code, name, relation, chain_layer FROM concept_stocks WHERE concept_id=?",
        (from_id,),
    ).fetchall():
        store.upsert_stock_relation(
            conn, to_id, s["code"], s["name"], s["relation"], s["chain_layer"]
        )
    # 迁证据
    conn.execute("UPDATE evidence SET concept_id=? WHERE concept_id=?", (to_id, from_id))
    # 迁产业链
    for n in conn.execute(
        "SELECT name, layer, sort FROM chain_nodes WHERE concept_id=?", (from_id,)
    ).fetchall():
        exists = conn.execute(
            "SELECT id FROM chain_nodes WHERE concept_id=? AND name=? AND layer=?",
            (to_id, n["name"], n["layer"]),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO chain_nodes(concept_id, name, layer, sort) VALUES(?,?,?,?)",
                (to_id, n["name"], n["layer"], n["sort"]),
            )
    conn.execute(
        "UPDATE concepts SET status='archived', updated_at=? WHERE id=?",
        (utcnow(), from_id),
    )
    conn.execute("UPDATE concepts SET updated_at=? WHERE id=?", (utcnow(), to_id))
    conn.execute(
        """INSERT INTO merge_log(from_id, to_id, decided_by, reason, snapshot_json, reverted, created_at)
           VALUES(?,?,?,?,?,0,?)""",
        (from_id, to_id, decided_by, reason, json.dumps(snap, ensure_ascii=False), utcnow()),
    )


def revert_last_merge(conn: sqlite3.Connection, to_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM merge_log WHERE to_id=? AND reverted=0 ORDER BY id DESC LIMIT 1",
        (to_id,),
    ).fetchone()
    if not row:
        return {"ok": False, "message": "没有可撤销的合并记录"}
    snap = json.loads(row["snapshot_json"] or "{}")
    from_snap = snap.get("from") or {}
    from_id = row["from_id"]
    # 恢复归档概念
    conn.execute(
        "UPDATE concepts SET status='official', updated_at=? WHERE id=?",
        (utcnow(), from_id),
    )
    # 尽量把仅属于 from 的别名撤回去（简化：恢复 snapshot 别名）
    for a in from_snap.get("aliases") or []:
        alias = a["alias"] if isinstance(a, dict) else a
        conn.execute("DELETE FROM concept_aliases WHERE concept_id=? AND alias=?", (to_id, alias))
        conn.execute(
            "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
            (from_id, alias, "unmerge"),
        )
    conn.execute("UPDATE merge_log SET reverted=1 WHERE id=?", (row["id"],))
    return {"ok": True, "from_id": from_id, "to_id": to_id}


def split_alias_to_new_concept(
    conn: sqlite3.Connection,
    *,
    concept_id: int,
    alias: str,
) -> int:
    """把某个别名拆成新概念；证据尽量按来源标题/摘句含别名的跟走。"""
    now = utcnow()
    new_id = store.create_concept(
        conn,
        canonical_name=alias,
        definition=f"自概念 #{concept_id} 拆出",
        source="manual_search",
        status="official",
        aliases=[],
    )
    conn.execute(
        "DELETE FROM concept_aliases WHERE concept_id=? AND alias=?",
        (concept_id, alias),
    )
    # 证据跟走：摘句/标题含别名
    like = f"%{alias}%"
    ev_ids = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM evidence WHERE concept_id=? AND (title LIKE ? OR excerpt LIKE ?)",
            (concept_id, like, like),
        ).fetchall()
    ]
    for eid in ev_ids:
        conn.execute("UPDATE evidence SET concept_id=? WHERE id=?", (new_id, eid))
    conn.execute("UPDATE concepts SET updated_at=? WHERE id IN (?,?)", (now, concept_id, new_id))
    return new_id


def list_pending_merges(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = rows_to_list(
        conn.execute(
            """SELECT pm.*, a.canonical_name AS a_name, b.canonical_name AS b_name
               FROM pending_merges pm
               JOIN concepts a ON a.id = pm.a_id
               JOIN concepts b ON b.id = pm.b_id
               WHERE pm.status='pending'
               ORDER BY pm.id DESC"""
        ).fetchall()
    )
    return rows


def decide_pending(conn: sqlite3.Connection, pending_id: int, accept: bool) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM pending_merges WHERE id=?", (pending_id,)).fetchone()
    if not row:
        return {"ok": False, "message": "记录不存在"}
    if accept:
        merge_concepts(
            conn,
            from_id=row["a_id"],
            to_id=row["b_id"],
            decided_by="user",
            reason=row["llm_reason"] or "用户确认合并",
        )
        conn.execute(
            "UPDATE pending_merges SET status='accepted' WHERE id=?", (pending_id,)
        )
    else:
        conn.execute(
            "UPDATE pending_merges SET status='rejected' WHERE id=?", (pending_id,)
        )
    return {"ok": True}
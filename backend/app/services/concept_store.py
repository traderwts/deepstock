from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..config import RELATIONS_RANK
from ..db import row_to_dict, rows_to_list, utcnow


def list_concepts(
    conn: sqlite3.Connection,
    *,
    tab: str = "all",
    q: str | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM concepts WHERE 1=1"
    params: list[Any] = []
    if tab == "watched":
        sql += " AND watched = 1"
    elif tab == "today":
        sql += " AND date(created_at) = date('now')"
    if q:
        like = f"%{q}%"
        sql += """ AND (
          canonical_name LIKE ? OR definition LIKE ? OR id IN (
            SELECT concept_id FROM concept_aliases WHERE alias LIKE ?
          ) OR id IN (
            SELECT concept_id FROM concept_stocks WHERE code LIKE ? OR name LIKE ?
          ) OR id IN (
            SELECT concept_id FROM evidence WHERE excerpt LIKE ? OR title LIKE ?
          )
        )"""
        params.extend([like, like, like, like, like, like, like])
    sql += " ORDER BY updated_at DESC"
    rows = rows_to_list(conn.execute(sql, params).fetchall())
    for c in rows:
        c["aliases"] = [
            r["alias"]
            for r in conn.execute(
                "SELECT alias FROM concept_aliases WHERE concept_id=? ORDER BY id",
                (c["id"],),
            ).fetchall()
        ]
        stock_count = conn.execute(
            "SELECT COUNT(*) AS n FROM concept_stocks WHERE concept_id=?",
            (c["id"],),
        ).fetchone()["n"]
        c["stock_count"] = stock_count
        ev = conn.execute(
            "SELECT published_at, created_at FROM evidence WHERE concept_id=? ORDER BY COALESCE(published_at, created_at) DESC LIMIT 1",
            (c["id"],),
        ).fetchone()
        c["latest_evidence_at"] = (ev["published_at"] or ev["created_at"]) if ev else None
    return rows


_ANNOUNCE_NOISE = (
    "股权激励",
    "股票期权",
    "权益分派",
    "利润分配",
    "分红",
    "回购公司股份",
    "股份变动",
    "投资者网上集体接待",
    "董事会决议",
    "监事会决议",
    "三季度报告",
    "半年度报告",
    "年度报告",
    "中期报告",
)


def _looks_like_raw_announcement(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if "公告" in t and len(t) <= 80:
        return True
    return any(k in t for k in _ANNOUNCE_NOISE)


def _merge_intro_onto_stock(stock: dict[str, Any], evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """把入库的个股介绍摊平到成分股。不把无关公告标题塞进鱼骨结论。"""
    del evidence  # 公告库另处用；鱼骨只展示写好的要点
    out = dict(stock)
    raw = (stock.get("intro_json") or "").strip()
    intro: dict[str, Any] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                intro = parsed
        except json.JSONDecodeError:
            intro = {}
    for key in (
        "headline",
        "intro",
        "chain_role",
        "revenue_share",
        "revenue_basis",
        "why_on_list",
        "evidence_points",
        "risks",
        "label",
    ):
        if key in intro and intro[key] not in (None, ""):
            out[key] = intro[key]
    if intro.get("chain_layer") and not out.get("chain_layer"):
        out["chain_layer"] = intro["chain_layer"]

    # 丢掉「全是公告标题」的假要点
    points = [
        p
        for p in (out.get("evidence_points") or [])
        if isinstance(p, str) and p.strip() and not _looks_like_raw_announcement(p)
    ]
    out["evidence_points"] = points[:5]
    if out.get("headline") and _looks_like_raw_announcement(str(out["headline"])):
        out["headline"] = ""

    has_body = any(
        out.get(k)
        for k in ("headline", "intro", "chain_role", "why_on_list")
    ) or bool(points)
    # revenue_share 单独不算「有结论」，避免只有「尚未核对」时看起来像有内容
    if not has_body:
        rel = out.get("relation") or "纯市场传说"
        if rel == "纯市场传说":
            out["headline"] = "目前仍是市场传闻关联"
            out["evidence_points"] = [
                "本轮未写出与概念相关的个股要点（不展示例行公告标题）"
            ]
        else:
            out["headline"] = f"关系档：{rel}"
            out["evidence_points"] = ["个股介绍尚未生成，可在下方对该股提问补要点"]
    return out


def get_concept(conn: sqlite3.Connection, concept_id: int) -> dict[str, Any] | None:
    c = row_to_dict(conn.execute("SELECT * FROM concepts WHERE id=?", (concept_id,)).fetchone())
    if not c:
        return None
    c["aliases"] = rows_to_list(
        conn.execute(
            "SELECT * FROM concept_aliases WHERE concept_id=? ORDER BY id",
            (concept_id,),
        ).fetchall()
    )
    evidence = rows_to_list(
        conn.execute(
            "SELECT * FROM evidence WHERE concept_id=? ORDER BY COALESCE(published_at, created_at) DESC",
            (concept_id,),
        ).fetchall()
    )
    stocks = rows_to_list(
        conn.execute(
            "SELECT * FROM concept_stocks WHERE concept_id=? ORDER BY relation, code",
            (concept_id,),
        ).fetchall()
    )
    c["stocks"] = [_merge_intro_onto_stock(s, evidence) for s in stocks]
    c["chain"] = rows_to_list(
        conn.execute(
            "SELECT * FROM chain_nodes WHERE concept_id=? ORDER BY CASE layer WHEN 'upstream' THEN 1 WHEN 'mid' THEN 2 ELSE 3 END, sort",
            (concept_id,),
        ).fetchall()
    )
    c["evidence"] = evidence
    return c


def existing_concepts_for_merge(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    out = []
    for c in conn.execute(
        "SELECT id, canonical_name, definition FROM concepts WHERE status != 'archived'"
    ).fetchall():
        aliases = [
            r["alias"]
            for r in conn.execute(
                "SELECT alias FROM concept_aliases WHERE concept_id=?", (c["id"],)
            ).fetchall()
        ]
        stocks = [
            {"code": r["code"], "name": r["name"]}
            for r in conn.execute(
                "SELECT code, name FROM concept_stocks WHERE concept_id=? LIMIT 12",
                (c["id"],),
            ).fetchall()
        ]
        out.append(
            {
                "id": c["id"],
                "canonical_name": c["canonical_name"],
                "definition": c["definition"],
                "aliases": aliases,
                "stocks": stocks,
            }
        )
    return out


def set_conclusion(conn: sqlite3.Connection, concept_id: int, conclusion: str) -> None:
    """写入搜索时的用户可见结论，广场原样展示。"""
    text = (conclusion or "").strip()
    if not text:
        return
    conn.execute(
        "UPDATE concepts SET conclusion=?, updated_at=? WHERE id=?",
        (text[:4000], utcnow(), concept_id),
    )


def delete_concept(conn: sqlite3.Connection, concept_id: int) -> bool:
    """删除概念及其别名/成分股/证据/产业链；搜索记录仅解除关联。"""
    row = conn.execute("SELECT id FROM concepts WHERE id=?", (concept_id,)).fetchone()
    if not row:
        return False
    conn.execute("DELETE FROM concept_aliases WHERE concept_id=?", (concept_id,))
    conn.execute("DELETE FROM concept_stocks WHERE concept_id=?", (concept_id,))
    conn.execute("DELETE FROM chain_nodes WHERE concept_id=?", (concept_id,))
    conn.execute("DELETE FROM evidence WHERE concept_id=?", (concept_id,))
    conn.execute("DELETE FROM pending_merges WHERE a_id=? OR b_id=?", (concept_id, concept_id))
    conn.execute(
        "UPDATE search_runs SET concept_id=NULL WHERE concept_id=?",
        (concept_id,),
    )
    conn.execute("DELETE FROM concepts WHERE id=?", (concept_id,))
    return True


def clear_all_concepts(conn: sqlite3.Connection) -> int:
    """清空概念广场全部概念。"""
    n = conn.execute("SELECT COUNT(*) AS n FROM concepts").fetchone()["n"]
    conn.execute("DELETE FROM concept_aliases")
    conn.execute("DELETE FROM concept_stocks")
    conn.execute("DELETE FROM chain_nodes")
    conn.execute("DELETE FROM evidence")
    conn.execute("DELETE FROM pending_merges")
    conn.execute("DELETE FROM merge_log")
    conn.execute("UPDATE search_runs SET concept_id=NULL")
    conn.execute("DELETE FROM concepts")
    return int(n)


def create_concept(
    conn: sqlite3.Connection,
    *,
    canonical_name: str,
    definition: str,
    source: str,
    status: str = "pending_verify",
    confidence: float = 0.5,
    aliases: list[str] | None = None,
) -> int:
    now = utcnow()
    cur = conn.execute(
        """INSERT INTO concepts(canonical_name, definition, status, confidence, source, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?)""",
        (canonical_name, definition, status, confidence, source, now, now),
    )
    cid = int(cur.lastrowid)
    for a in aliases or []:
        a = a.strip()
        if not a or a == canonical_name:
            continue
        conn.execute(
            "INSERT OR IGNORE INTO concept_aliases(concept_id, alias, source) VALUES(?,?,?)",
            (cid, a, source),
        )
    return cid


def upsert_stock_relation(
    conn: sqlite3.Connection,
    concept_id: int,
    code: str,
    name: str,
    relation: str,
    chain_layer: str | None = None,
    *,
    allow_downgrade: bool = False,
) -> None:
    """同一概念下只保留一条边。默认更强档覆盖；财报终裁可 allow_downgrade 纠正误抬。"""
    from .stock_name_filter import is_plausible_stock_name

    code = (code or "").strip()
    code = code.zfill(6) if code.isdigit() else code
    name = (name or "").strip()
    # 拒绝「公开信息」这类脏名；无 6 位代码也不入库（避免空 code 占位）
    if len(code) != 6 or not is_plausible_stock_name(name, code):
        return
    existing = conn.execute(
        "SELECT relation FROM concept_stocks WHERE concept_id=? AND code=?",
        (concept_id, code),
    ).fetchone()
    now = utcnow()
    if existing:
        old = existing["relation"]
        if allow_downgrade or RELATIONS_RANK.get(relation, 0) >= RELATIONS_RANK.get(old, 0):
            conn.execute(
                "UPDATE concept_stocks SET name=?, relation=?, chain_layer=COALESCE(?, chain_layer), updated_at=? WHERE concept_id=? AND code=?",
                (name, relation, chain_layer, now, concept_id, code),
            )
    else:
        conn.execute(
            "INSERT INTO concept_stocks(concept_id, code, name, relation, chain_layer, updated_at) VALUES(?,?,?,?,?,?)",
            (concept_id, code, name, relation, chain_layer, now),
        )
    conn.execute(
        "INSERT OR REPLACE INTO stock_names(code, name) VALUES(?,?)",
        (code, name),
    )
    conn.execute("UPDATE concepts SET updated_at=? WHERE id=?", (now, concept_id))


def save_stock_intro(
    conn: sqlite3.Connection,
    concept_id: int,
    code: str,
    intro: dict[str, Any],
) -> None:
    """保存搜索时写的个股介绍，概念页鱼骨原样用。"""
    code = (code or "").strip()
    code = code.zfill(6) if code.isdigit() else code
    if len(code) != 6 or not isinstance(intro, dict):
        return
    payload = {
        k: intro.get(k)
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
    layer = intro.get("chain_layer") or intro.get("layer")
    conn.execute(
        """UPDATE concept_stocks
           SET intro_json=?, chain_layer=COALESCE(?, chain_layer), updated_at=?
           WHERE concept_id=? AND code=?""",
        (json.dumps(payload, ensure_ascii=False), layer, utcnow(), concept_id, code),
    )


def add_evidence(conn: sqlite3.Connection, payload: dict[str, Any]) -> int:
    now = utcnow()
    cur = conn.execute(
        """INSERT INTO evidence(
            concept_id, code, chain_node_id, kind, title, source, url, published_at,
            excerpt, supports, hypothesis_or_fact, created_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            payload["concept_id"],
            payload.get("code"),
            payload.get("chain_node_id"),
            payload["kind"],
            payload.get("title") or "",
            payload.get("source") or "",
            payload.get("url") or "",
            payload.get("published_at"),
            payload.get("excerpt") or "",
            1 if payload.get("supports", True) else 0,
            payload.get("hypothesis_or_fact") or "hypothesis",
            now,
        ),
    )
    return int(cur.lastrowid)


def replace_chain(conn: sqlite3.Connection, concept_id: int, nodes: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM chain_nodes WHERE concept_id=?", (concept_id,))
    for i, n in enumerate(nodes):
        conn.execute(
            "INSERT INTO chain_nodes(concept_id, name, layer, sort) VALUES(?,?,?,?)",
            (concept_id, n["name"], n["layer"], n.get("sort", i)),
        )


def get_stock_page(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    code = code.zfill(6) if code.isdigit() else code
    name_row = conn.execute("SELECT name FROM stock_names WHERE code=?", (code,)).fetchone()
    name = name_row["name"] if name_row else code
    links = rows_to_list(
        conn.execute(
            """SELECT cs.*, c.canonical_name, c.id AS concept_id
               FROM concept_stocks cs JOIN concepts c ON c.id = cs.concept_id
               WHERE cs.code=?""",
            (code,),
        ).fetchall()
    )
    evidence = rows_to_list(
        conn.execute(
            "SELECT * FROM evidence WHERE code=? ORDER BY COALESCE(published_at, created_at) DESC",
            (code,),
        ).fetchall()
    )
    return {"code": code, "name": name, "concepts": links, "evidence": evidence}


def search_run_update(conn: sqlite3.Connection, run_id: int, **fields: Any) -> None:
    fields["updated_at"] = utcnow()
    keys = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE search_runs SET {keys} WHERE id=?", (*fields.values(), run_id))


def create_search_run(conn: sqlite3.Connection, query: str, source: str) -> int:
    now = utcnow()
    cur = conn.execute(
        """INSERT INTO search_runs(
             query, source, status, stage, message, progress, progress_label, created_at, updated_at
           ) VALUES(?,?,?,?,?,?,?,?,?)""",
        (query, source, "running", "boot", "启动深度思考", 0, "启动", now, now),
    )
    return int(cur.lastrowid)
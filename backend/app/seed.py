"""可选演示数据，便于第一次打开概念广场。"""
from __future__ import annotations

from .db import get_db, init_db, utcnow
from .services import concept_store as store


def seed_demo() -> None:
    init_db()
    with get_db() as conn:
        exists = conn.execute("SELECT COUNT(*) AS n FROM concepts").fetchone()["n"]
        if exists:
            return
        cid = store.create_concept(
            conn,
            canonical_name="具身智能",
            definition="舆情与产业交叉的机器人/具身智能主题草稿（演示数据，非投资建议）。",
            source="manual_search",
            status="official",
            confidence=0.55,
            aliases=["人形机器人", "机器人概念"],
        )
        store.replace_chain(
            conn,
            cid,
            [
                {"name": "减速器/丝杠", "layer": "upstream", "sort": 0},
                {"name": "本体/整机", "layer": "mid", "sort": 0},
                {"name": "场景应用", "layer": "downstream", "sort": 0},
            ],
        )
        store.upsert_stock_relation(conn, cid, "688169", "石头科技", "纯市场传说", "downstream")
        store.upsert_stock_relation(conn, cid, "002230", "科大讯飞", "仅公告布局", "mid")
        store.add_evidence(
            conn,
            {
                "concept_id": cid,
                "code": None,
                "kind": "web",
                "title": "演示：网页舆情摘句",
                "source": "demo",
                "url": "https://example.com",
                "published_at": utcnow()[:10],
                "excerpt": "这是演示证据。正式关系必须以公告/财报为准。",
                "supports": True,
                "hypothesis_or_fact": "hypothesis",
            },
        )
        print("seeded demo concept", cid)


if __name__ == "__main__":
    seed_demo()
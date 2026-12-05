from __future__ import annotations

import json
from typing import Any

from ..db import get_db, utcnow
from ..services import concept_store as store
from ..services import merge_service
from ..services.plaza_persist import persist_search_result_to_plaza
from . import announcements, filings, hypothesis, intros
from .evidence_rules import should_persist_evidence
from .progress import set_progress
from ..sources import cninfo


async def run_concept_search(
    query: str,
    *,
    source: str = "manual_search",
    selected_stocks: list[dict[str, str]] | None = None,
    run_id: int | None = None,
    include_jiuyan: bool = True,
    pause_after_hypothesis: bool = False,
) -> dict[str, Any]:
    """三步流水线。手搜与日报共用。

    pause_after_hypothesis=True 时只跑假说层，把名单交给前端勾选。
    再带 selected_stocks 续跑公告+求证。
    """
    with get_db() as conn:
        if run_id is None:
            run_id = store.create_search_run(conn, query, source)
        else:
            store.search_run_update(
                conn, run_id, status="running", stage="boot", message="启动分层研究"
            )
    set_progress(
        run_id,
        stage="boot",
        message="启动分层研究任务",
        progress=2,
        progress_label="启动",
        status="running",
    )

    # —— 1 假说层（含深度思考进度）——
    try:
        hypo = await hypothesis.build_hypothesis(
            query, include_jiuyan=include_jiuyan, run_id=run_id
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
        raise

    with get_db() as conn:
        store.search_run_update(
            conn,
            run_id,
            stage="awaiting_selection",
            message="分层理解完成，等待确认名单",
            progress=80,
            progress_label="等待确认名单",
            status="awaiting_selection",
            hypothesis_json=json.dumps(hypo, ensure_ascii=False),
            result_json=json.dumps(
                {
                    "run_id": run_id,
                    "stage": "awaiting_selection",
                    "hypothesis": hypo,
                    "concept_id": None,
                },
                ensure_ascii=False,
            ),
        )

    if pause_after_hypothesis and not selected_stocks:
        return {
            "run_id": run_id,
            "stage": "awaiting_selection",
            "hypothesis": hypo,
            "concept_id": None,
        }

    candidates = selected_stocks or [
        {"code": s.get("code") or "", "name": s.get("name") or "", "from": s.get("from")}
        for s in hypo.get("rumored_stocks") or []
    ]
    candidates = await cninfo.enrich_candidates_with_codes(candidates)

    # 别名合并 + 建/并概念
    with get_db() as conn:
        store.search_run_update(conn, run_id, stage="merge", message="LLM 别名合并判断")
        merge_result = await merge_service.resolve_on_ingest(
            conn,
            new_name=hypo["canonical_name"],
            new_definition=hypo.get("definition") or "",
            new_aliases=hypo.get("aliases") or [],
            new_stocks=candidates,
            source=source,
        )
        concept_id = merge_result["concept_id"]
        # 写假说证据
        for ev in hypo.get("evidence") or []:
            if should_persist_evidence(ev):
                store.add_evidence(conn, {**ev, "concept_id": concept_id})
        if hypo.get("chain"):
            store.replace_chain(conn, concept_id, hypo["chain"])
        # 假说名单先以传说入库，后续升级；务必写入 chain_layer 以免中游空白
        for s in candidates:
            if not (s.get("code") or s.get("name")):
                continue
            store.upsert_stock_relation(
                conn,
                concept_id,
                s.get("code") or "",
                s.get("name") or s.get("code") or "",
                "纯市场传说",
                s.get("chain_layer") or s.get("layer"),
            )
        store.search_run_update(conn, run_id, concept_id=concept_id)

    # —— 2 公告收窄 ——
    with get_db() as conn:
        store.search_run_update(
            conn, run_id, stage="announcements", message="公告收窄：并购/投资/合同/问询等"
        )

    narrowed = await announcements.narrow_by_announcements(
        hypo["canonical_name"],
        hypo.get("aliases") or [],
        candidates,
        run_id=run_id,
    )

    with get_db() as conn:
        for ev in narrowed.get("evidence") or []:
            if should_persist_evidence(ev):
                store.add_evidence(conn, {**ev, "concept_id": concept_id})
        for s in narrowed.get("stocks") or []:
            if s.get("code") or s.get("name"):
                store.upsert_stock_relation(
                    conn,
                    concept_id,
                    s.get("code") or "",
                    s.get("name") or "",
                    s.get("temp_relation") or "纯市场传说",
                    s.get("chain_layer") or s.get("layer"),
                )

    # —— 3 财报求证 ——
    set_progress(
        run_id,
        stage="filings",
        message="财报/MD&A/业绩摘要求证中",
        progress=93,
        progress_label="求证中",
        status="running",
    )
    with get_db() as conn:
        store.search_run_update(
            conn, run_id, stage="filings", message="财报与调研求证"
        )

    verified = await filings.verify_with_filings(
        hypo["canonical_name"],
        hypo.get("chain_narrative") or hypo.get("definition") or "",
        narrowed.get("stocks") or [],
        search_keywords=hypo.get("search_keywords") or [],
        announcement_evidence=narrowed.get("evidence") or [],
        run_id=run_id,
    )

    with get_db() as conn:
        for ev in verified.get("evidence") or []:
            if should_persist_evidence(ev):
                store.add_evidence(conn, {**ev, "concept_id": concept_id})
        for s in verified.get("stocks") or []:
            store.upsert_stock_relation(
                conn,
                concept_id,
                s.get("code") or "",
                s.get("name") or "",
                s.get("relation") or "纯市场传说",
                s.get("chain_layer") or s.get("layer"),
                allow_downgrade=True,
            )
        conf = 0.7 if any(
            x.get("relation") in {"收入已兑现", "订单或在建", "仅公告布局"}
            for x in verified.get("stocks") or []
        ) else 0.45
        conn.execute(
            "UPDATE concepts SET status=?, confidence=?, source=?, updated_at=? WHERE id=?",
            ("official", conf, source, utcnow(), concept_id),
        )
        concept = store.get_concept(conn, concept_id)

    rel_map = {
        (s.get("code") or s.get("name") or ""): s.get("relation") or ""
        for s in verified.get("stocks") or []
    }
    role_map = {
        (s.get("code") or s.get("name") or ""): s
        for s in (candidates or []) + (narrowed.get("stocks") or [])
    }
    # 全部有代码的票都写介绍并录入广场，不只前几只
    stocks_for_intro = []
    seen_codes: set[str] = set()
    for s in (verified.get("stocks") or []) + (narrowed.get("stocks") or []) + (candidates or []):
        if not isinstance(s, dict):
            continue
        key = s.get("code") or s.get("name") or ""
        code = "".join(ch for ch in str(s.get("code") or "") if ch.isdigit())
        dedupe = code if len(code) == 6 else key
        if not dedupe or dedupe in seen_codes:
            continue
        seen_codes.add(dedupe)
        base = role_map.get(key) or role_map.get(code) or {}
        stocks_for_intro.append({**base, **s})

    set_progress(
        run_id,
        stage="intros",
        message="整理结论要点",
        progress=97,
        progress_label="整理结论",
        status="running",
    )
    final_intros = await intros.write_stock_intros(
        concept_name=hypo["canonical_name"],
        definition=hypo.get("definition") or "",
        chain_narrative=hypo.get("chain_narrative") or "",
        stocks=stocks_for_intro,
        materials=(narrowed.get("evidence") or []) + (verified.get("evidence") or []),
        relations=rel_map,
        phase="verified",
    )

    rel_lines = [
        f"- {s.get('name') or ''}({s.get('code') or ''})：{s.get('relation') or '纯市场传说'}"
        for s in stocks_for_intro
    ]
    payload = {
        "run_id": run_id,
        "stage": "done",
        "hypothesis": hypo,
        "merge": merge_result,
        "concept_id": concept_id,
        "inquiries": narrowed.get("inquiries") or [],
        "intros": final_intros,
        "assistant_summary": (
            f"- 「{hypo['canonical_name']}」已求证入库（#{concept_id}）\n"
            + "\n".join(rel_lines[:20])
        ),
        "announcement_digest": narrowed.get("digest") or [],
        "filing_digest": verified.get("digest") or [],
        "fetch_log": (narrowed.get("fetch_log") or []) + (verified.get("fetch_log") or []),
    }
    with get_db() as conn:
        # 搜索结果全量录入概念广场
        persist_search_result_to_plaza(
            conn, concept_id, payload, conclusion=payload["assistant_summary"]
        )
        concept = store.get_concept(conn, concept_id)
        payload["concept"] = concept
        store.search_run_update(
            conn,
            run_id,
            status="done",
            stage="done",
            message="完成",
            progress=100,
            progress_label="完成",
            concept_id=concept_id,
            result_json=json.dumps(payload, ensure_ascii=False),
        )
    set_progress(
        run_id,
        stage="done",
        message="完成",
        progress=100,
        progress_label="完成",
        status="done",
    )
    return payload


async def continue_search_after_selection(
    run_id: int,
    selected_stocks: list[dict[str, str]],
) -> dict[str, Any]:
    """复用假说层结果，从公告收窄继续，避免重复联网检索。"""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM search_runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise ValueError("search_run 不存在")
        hypo = json.loads(row["hypothesis_json"] or "{}")
        source = row["source"]
        if not hypo:
            raise ValueError("该任务没有假说结果，请重新搜索")
        store.search_run_update(
            conn, run_id, status="running", stage="merge", message="LLM 别名合并判断"
        )

    # 把假说层的链上角色拼回候选，便于公告后续介绍
    by_key = {
        f"{(s.get('code') or '')}|{(s.get('name') or '')}": s
        for s in (hypo.get("rumored_stocks") or [])
    }
    by_name = {
        (s.get("name") or "").strip(): s
        for s in (hypo.get("rumored_stocks") or [])
        if (s.get("name") or "").strip()
    }
    candidates = []
    for s in selected_stocks:
        key = f"{(s.get('code') or '')}|{(s.get('name') or '')}"
        base = by_key.get(key) or by_name.get((s.get("name") or "").strip()) or {}
        candidates.append({**base, **s})
    candidates = await cninfo.enrich_candidates_with_codes(candidates)

    with get_db() as conn:
        merge_result = await merge_service.resolve_on_ingest(
            conn,
            new_name=hypo["canonical_name"],
            new_definition=hypo.get("chain_narrative")
            or hypo.get("definition")
            or "",
            new_aliases=hypo.get("aliases") or [],
            new_stocks=candidates,
            source=source,
        )
        concept_id = merge_result["concept_id"]
        for ev in hypo.get("evidence") or []:
            if should_persist_evidence(ev):
                store.add_evidence(conn, {**ev, "concept_id": concept_id})
        if hypo.get("chain"):
            store.replace_chain(conn, concept_id, hypo["chain"])
        for s in candidates:
            if not (s.get("code") or s.get("name")):
                continue
            store.upsert_stock_relation(
                conn,
                concept_id,
                s.get("code") or "",
                s.get("name") or s.get("code") or "",
                "纯市场传说",
                s.get("chain_layer"),
            )
        store.search_run_update(
            conn,
            run_id,
            concept_id=concept_id,
            stage="announcements",
            message="公告收窄",
            progress=88,
            progress_label="巨潮公告收窄",
            status="running",
        )

    set_progress(
        run_id,
        stage="announcements",
        message="巨潮公告收窄中",
        progress=88,
        progress_label="巨潮公告收窄",
        status="running",
    )

    keywords = hypo.get("search_keywords") or []
    narrowed = await announcements.narrow_by_announcements(
        hypo["canonical_name"],
        hypo.get("aliases") or [],
        candidates,
        search_keywords=keywords,
        run_id=run_id,
    )

    with get_db() as conn:
        for ev in narrowed.get("evidence") or []:
            if should_persist_evidence(ev):
                store.add_evidence(conn, {**ev, "concept_id": concept_id})
        for s in narrowed.get("stocks") or []:
            if s.get("code") or s.get("name"):
                store.upsert_stock_relation(
                    conn,
                    concept_id,
                    s.get("code") or "",
                    s.get("name") or "",
                    s.get("temp_relation") or "纯市场传说",
                    s.get("chain_layer"),
                )
        store.search_run_update(
            conn,
            run_id,
            stage="filings",
            message="财报与调研求证",
            progress=94,
            progress_label="财报/IR 求证",
        )

    set_progress(
        run_id,
        stage="filings",
        message="财报/IR 求证中",
        progress=94,
        progress_label="财报/IR 求证",
        status="running",
    )

    verified = await filings.verify_with_filings(
        hypo["canonical_name"],
        hypo.get("chain_narrative") or hypo.get("definition") or "",
        narrowed.get("stocks") or [],
        search_keywords=keywords,
        announcement_evidence=narrowed.get("evidence") or [],
        run_id=run_id,
    )

    with get_db() as conn:
        for ev in verified.get("evidence") or []:
            if should_persist_evidence(ev):
                store.add_evidence(conn, {**ev, "concept_id": concept_id})
        for s in verified.get("stocks") or []:
            store.upsert_stock_relation(
                conn,
                concept_id,
                s.get("code") or "",
                s.get("name") or "",
                s.get("relation") or "纯市场传说",
                s.get("chain_layer"),
                allow_downgrade=True,
            )
        conf = 0.7 if any(
            x.get("relation") in {"收入已兑现", "订单或在建", "仅公告布局"}
            for x in verified.get("stocks") or []
        ) else 0.45
        conn.execute(
            "UPDATE concepts SET status=?, confidence=?, source=?, updated_at=? WHERE id=?",
            ("official", conf, source, utcnow(), concept_id),
        )
        concept = store.get_concept(conn, concept_id)

    set_progress(
        run_id,
        stage="intros",
        message="根据公告/财报重写个股介绍",
        progress=97,
        progress_label="更新个股介绍",
        status="running",
    )

    rel_map = {
        (s.get("code") or s.get("name") or ""): s.get("relation") or ""
        for s in verified.get("stocks") or []
    }
    role_map = {
        (s.get("code") or s.get("name") or ""): s
        for s in (candidates or []) + (narrowed.get("stocks") or [])
    }
    stocks_for_intro = []
    seen_codes: set[str] = set()
    for s in (verified.get("stocks") or []) + (narrowed.get("stocks") or []) + (candidates or []):
        if not isinstance(s, dict):
            continue
        key = s.get("code") or s.get("name") or ""
        code = "".join(ch for ch in str(s.get("code") or "") if ch.isdigit())
        dedupe = code if len(code) == 6 else key
        if not dedupe or dedupe in seen_codes:
            continue
        seen_codes.add(dedupe)
        base = role_map.get(key) or role_map.get(code) or {}
        stocks_for_intro.append({**base, **s})

    final_intros = await intros.write_stock_intros(
        concept_name=hypo["canonical_name"],
        definition=hypo.get("definition") or "",
        chain_narrative=hypo.get("chain_narrative") or "",
        stocks=stocks_for_intro,
        materials=(narrowed.get("evidence") or []) + (verified.get("evidence") or []),
        relations=rel_map,
        phase="verified",
    )

    ann_n = len(narrowed.get("digest") or [])
    fil_n = len(verified.get("digest") or [])
    rel_lines = [
        f"- {s.get('name') or ''}({s.get('code') or ''})：{s.get('relation') or '纯市场传说'}"
        for s in stocks_for_intro
    ]
    rel_block = "\n".join(rel_lines) if rel_lines else "- （无）"
    assistant_done = (
        f"已经把 **{hypo['canonical_name']}** 走完材料核对并入库（#{concept_id}）。\n\n"
        f"本轮实际拉取：公告相关 {ann_n} 条，财报/IR {fil_n} 条。\n"
        f"关系摘要：\n{rel_block}\n\n"
        "下面每只股票会写清链上角色和营收占比依据；没有年报依据的会直说缺数据。"
        "无正文摘句的不进正式关系；问询函只作降温。"
    )

    payload = {
        "run_id": run_id,
        "stage": "done",
        "hypothesis": hypo,
        "merge": merge_result,
        "concept_id": concept_id,
        "inquiries": narrowed.get("inquiries") or [],
        "intros": final_intros,
        "assistant_summary": assistant_done,
        "announcement_digest": narrowed.get("digest") or [],
        "filing_digest": verified.get("digest") or [],
        "fetch_log": (narrowed.get("fetch_log") or []) + (verified.get("fetch_log") or []),
        "keywords_used": narrowed.get("keywords_used") or keywords,
    }
    with get_db() as conn:
        persist_search_result_to_plaza(conn, concept_id, payload, conclusion=assistant_done)
        concept = store.get_concept(conn, concept_id)
        payload["concept"] = concept
        store.search_run_update(
            conn,
            run_id,
            status="done",
            stage="done",
            message="完成",
            progress=100,
            progress_label="完成",
            concept_id=concept_id,
            result_json=json.dumps(payload, ensure_ascii=False),
        )
    return payload


async def run_daily_update() -> dict[str, Any]:
    """日报：韭研公社 → pending_verify 草稿 → 同一套三步流水线。"""
    from ..sources import jiuyan

    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO ingest_runs(source, status, summary_json, created_at, updated_at)
               VALUES(?,?,?,?,?)""",
            ("jiuyan", "running", "{}", utcnow(), utcnow()),
        )
        ingest_id = int(cur.lastrowid)

    articles = await jiuyan.fetch_hot_articles(limit=10)
    themes = jiuyan.extract_theme_hints(articles)

    created: list[dict[str, Any]] = []
    upgraded: list[dict[str, Any]] = []
    inquiries: list[dict[str, Any]] = []
    pending_merges: list[Any] = []
    errors: list[str] = []

    for art in articles:
        if art.get("error"):
            errors.append(art.get("excerpt") or art.get("title") or "抓取失败")

    for theme in themes[:5]:
        name = theme["name"]
        try:
            result = await run_concept_search(
                name,
                source="daily",
                include_jiuyan=False,
                pause_after_hypothesis=False,
            )
            created.append(
                {
                    "name": name,
                    "concept_id": result.get("concept_id"),
                    "merge": (result.get("merge") or {}).get("action"),
                }
            )
            inquiries.extend(result.get("inquiries") or [])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")

    with get_db() as conn:
        pending_merges = merge_service.list_pending_merges(conn)
        # 今日关系升级粗摘要
        rows = conn.execute(
            """SELECT cs.code, cs.name, cs.relation, c.canonical_name, c.id AS concept_id
               FROM concept_stocks cs JOIN concepts c ON c.id=cs.concept_id
               WHERE date(cs.updated_at)=date('now') AND cs.relation != '纯市场传说'"""
        ).fetchall()
        upgraded = [dict(r) for r in rows]
        summary = {
            "new_themes": created,
            "upgraded_stocks": upgraded,
            "inquiries": [
                {"title": i.get("title"), "code": i.get("code"), "url": i.get("url")}
                for i in inquiries[:20]
            ],
            "pending_merges": pending_merges,
            "errors": errors,
            "source": "韭研公社",
        }
        conn.execute(
            "UPDATE ingest_runs SET status=?, summary_json=?, updated_at=? WHERE id=?",
            ("done" if not errors else "done_with_errors", json.dumps(summary, ensure_ascii=False), utcnow(), ingest_id),
        )

    return {"ingest_id": ingest_id, "summary": summary}
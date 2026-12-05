from __future__ import annotations

import re
from typing import Any

from ..sources import cninfo
from .evidence_rules import evidence_is_usable
from .progress import set_progress


async def narrow_by_announcements(
    concept_name: str,
    aliases: list[str],
    candidates: list[dict[str, Any]],
    search_keywords: list[str] | None = None,
    run_id: int | None = None,
) -> dict[str, Any]:
    """公告收窄：关键词检索 + 下载正文摘句（无文本层跳过）。

    证据纪律：仅标题命中不得抬到正式档；问询函单列且不作看多证据。
    """
    keywords = [concept_name, *[a for a in aliases if a], *(search_keywords or [])]
    seen: set[str] = set()
    keywords = [k for k in keywords if k and not (k in seen or seen.add(k))]

    # 缺代码先补，否则巨潮无法绑定 orgId
    candidates = await cninfo.enrich_candidates_with_codes(candidates)
    total = max(len(candidates), 1)
    # 名单多时少下正文，避免 UI 长时间停在 88%
    body_limit = 2 if len(candidates) >= 6 else 4

    narrowed: list[dict[str, Any]] = []
    inquiries_all: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    digest: list[dict[str, Any]] = []
    fetch_log: list[str] = []
    skipped_total = 0
    body_total = 0

    for idx, stock in enumerate(candidates):
        code = re.sub(r"\D", "", stock.get("code") or "")
        name = stock.get("name") or ""
        if run_id is not None:
            pct = 88.0 + 5.0 * (idx / total)
            set_progress(
                run_id,
                stage="announcements",
                message=f"巨潮公告收窄 {idx + 1}/{total}：{name or code or '?'}",
                progress=pct,
                progress_label=f"公告 {idx + 1}/{total}",
                status="running",
            )
        if len(code) != 6:
            narrowed.append(
                {
                    **stock,
                    "temp_relation": "纯市场传说",
                    "announcement_hits": 0,
                    "announcement_body_hits": 0,
                    "has_inquiry": False,
                    "usable_announcement_evidence": [],
                    "note": "缺股票代码，无法向巨潮检索公告",
                }
            )
            fetch_log.append(f"{name or '?'}：缺代码，跳过巨潮")
            continue

        fetch_log.append(f"{name}({code})：检索巨潮公告（关键词 {keywords[:5]}）…")
        packed = await cninfo.filter_relevant_announcements(code, keywords)
        anns = packed["announcements"]
        inquiries = packed["inquiries"]

        if packed.get("raw_error"):
            fetch_log.append(f"{name}({code})：巨潮失败 — {packed['raw_error']}")

        # 正文摘句：控制每只股票下载数量
        anns, stats_a = await cninfo.enrich_with_body(
            anns, keywords=keywords, limit=body_limit
        )
        inquiries, stats_i = await cninfo.enrich_with_body(
            inquiries, keywords=keywords, limit=min(2, body_limit)
        )
        skipped_total += stats_a["skipped_no_text"] + stats_i["skipped_no_text"]
        body_total += stats_a["with_body"] + stats_i["with_body"]
        fetch_log.append(
            f"{name}({code})：公告标题命中 {len(anns)}，问询 {len(inquiries)}；"
            f"读到正文 {stats_a['with_body'] + stats_i['with_body']}，"
            f"无文本层跳过 {stats_a['skipped_no_text'] + stats_i['skipped_no_text']}"
        )

        inquiries_all.extend(inquiries)
        usable_for_stock: list[dict[str, Any]] = []
        for a in anns + inquiries:
            if a.get("error"):
                continue
            is_inquiry = a.get("kind") == "inquiry" or a.get("is_inquiry")
            item = {
                "kind": "inquiry" if is_inquiry else (a.get("kind") or "announcement"),
                "title": a.get("title") or "",
                "source": a.get("source") or "巨潮资讯",
                "url": a.get("url") or "",
                "published_at": a.get("published_at"),
                "excerpt": a.get("excerpt") or a.get("title") or "",
                "code": code,
                "name": name,
                "has_body": bool(a.get("has_body")),
                "skipped_no_text": bool(a.get("skipped_no_text")),
                "skip_reason": a.get("skip_reason") or "",
                "supports": not is_inquiry,
                "hypothesis_or_fact": "fact" if a.get("has_body") and not is_inquiry else "hypothesis",
            }
            evidence.append(item)
            digest.append(item)
            if evidence_is_usable(item):
                usable_for_stock.append(item)

        has_inquiry = bool(inquiries)
        hits = len([a for a in anns if not a.get("error")])

        def _concept_relevant(a: dict[str, Any]) -> bool:
            blob = f"{a.get('title') or ''} {a.get('excerpt') or ''}"
            # 排除过宽单字噪音：至少用长度>=2 的概念词
            keys = [k for k in keywords if isinstance(k, str) and len(k) >= 2]
            return any(k in blob for k in keys)

        body_hits = 0
        for a in anns:
            if a.get("error") or not a.get("has_body"):
                continue
            probe = {
                "excerpt": a.get("excerpt"),
                "url": a.get("url"),
                "has_body": a.get("has_body"),
                "skipped_no_text": a.get("skipped_no_text"),
                "kind": a.get("kind") or "announcement",
                "supports": True,
            }
            if evidence_is_usable(probe) and _concept_relevant(a):
                body_hits += 1
        # 可用证据也过滤到与概念相关
        usable_for_stock = [e for e in usable_for_stock if _concept_relevant(e)]
        # 证据纪律：无「概念相关」正文摘句不抬正式档
        temp = "仅公告布局" if body_hits else "纯市场传说"
        note = ""
        if has_inquiry:
            note = "存在问询/关注函，不作看多证据"
        if hits and not body_hits:
            note = (note + "；" if note else "") + "有标题命中但无概念相关正文摘句，不进正式关系"
        narrowed.append(
            {
                "code": code,
                "name": name or code,
                "chain_role": stock.get("chain_role"),
                "chain_layer": stock.get("chain_layer") or stock.get("layer"),
                "temp_relation": temp,
                "announcement_hits": hits,
                "announcement_body_hits": body_hits,
                "has_inquiry": has_inquiry,
                "usable_announcement_evidence": usable_for_stock[:6],
                "note": note,
                "from": stock.get("from"),
            }
        )

    fetch_log.append(f"合计：读到公告正文 {body_total} 条，无文本层跳过 {skipped_total} 条")
    return {
        "stocks": narrowed,
        "inquiries": inquiries_all,
        "evidence": evidence,
        "digest": digest,
        "fetch_log": fetch_log,
        "keywords_used": keywords,
        "stats": {"with_body": body_total, "skipped_no_text": skipped_total},
    }

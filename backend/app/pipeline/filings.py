from __future__ import annotations

import json
import re
from typing import Any

from ..config import PROMPTS_DIR, RELATIONS_RANK
from ..llm.client import LLMError, chat_json
from ..llm.templates import fill_template
from ..sources import annual_sync, cninfo, local_filings, performance_web
from ..sources.cninfo import is_full_annual_report_title
from ..sources.pdf_text import pick_excerpt
from .evidence_rules import clamp_relation, evidence_is_usable
from .progress import set_progress


def _load_prompt() -> dict[str, Any]:
    return json.loads((PROMPTS_DIR / "relation_judge.json").read_text(encoding="utf-8"))


def _local_ev(item: dict[str, Any], code: str, name: str) -> dict[str, Any]:
    return {
        "kind": item.get("kind") or "filing",
        "title": item.get("title") or "",
        "source": item.get("source") or "本地年报文本库",
        "url": item.get("url") or "",
        "published_at": item.get("published_at"),
        "excerpt": (item.get("excerpt") or "")[:800],
        "code": code or None,
        "name": name,
        "has_body": bool(item.get("has_body", True)),
        "supports": True,
        "hypothesis_or_fact": "fact",
    }


async def verify_with_filings(
    concept_name: str,
    definition: str,
    narrowed_stocks: list[dict[str, Any]],
    search_keywords: list[str] | None = None,
    announcement_evidence: list[dict[str, Any]] | None = None,
    run_id: int | None = None,
) -> dict[str, Any]:
    """财报求证：本地年报优先；缺则慢同步一只；再裁判四档（带证据纪律）。"""
    prompt = _load_prompt()
    finals: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    digest: list[dict[str, Any]] = []
    fetch_log: list[str] = []
    keys = [concept_name, *(search_keywords or [])]
    keys = [k for k in keys if k]
    skipped_total = 0
    body_total = 0
    ann_ev_all = [e for e in (announcement_evidence or []) if isinstance(e, dict)]

    # 补代码
    narrowed_stocks = await cninfo.enrich_candidates_with_codes(narrowed_stocks)
    total = max(len(narrowed_stocks), 1)

    for idx, stock in enumerate(narrowed_stocks):
        code = re.sub(r"\D", "", stock.get("code") or "")
        name = stock.get("name") or code
        if run_id is not None:
            pct = 93.0 + 4.0 * (idx / total)
            set_progress(
                run_id,
                stage="filings",
                message=f"财报/IR 求证 {idx + 1}/{total}：{name or code or '?'}",
                progress=pct,
                progress_label=f"财报 {idx + 1}/{total}",
                status="running",
            )
        filing_ev: list[dict[str, Any]] = []

        local = local_filings.find_local_filings(code) if code else []
        for item in local:
            ev = _local_ev(item, code, name)
            filing_ev.append(ev)
            evidence.append(ev)
            digest.append(ev)
            if ev["has_body"]:
                body_total += 1

        if code and not any(x.get("has_body") for x in filing_ev):
            fetch_log.append(f"{name}({code})：本地无年报，慢同步最新年报（抽完删 PDF）…")
            ensured = await annual_sync.ensure_annual_text(code, name)
            sync = ensured.get("sync") or {}
            if ensured.get("ok") and ensured.get("item"):
                ev = _local_ev(ensured["item"], code, name)
                full = ensured["item"].get("full_text") or ev["excerpt"]
                ev["excerpt"] = pick_excerpt(full, keys, max_len=480) or ev["excerpt"]
                filing_ev.append(ev)
                evidence.append(ev)
                digest.append(ev)
                body_total += 1
                fetch_log.append(
                    f"{name}({code})：年报入库成功"
                    f"（{sync.get('year') or ''} {sync.get('chars') or 0} 字）"
                )
            else:
                reason = sync.get("reason") or "同步失败"
                skipped_total += 1
                fetch_log.append(f"{name}({code})：年报同步失败 — {reason}")

            remote = await local_filings.search_cninfo_filings(code, keys)
            remote_extra = [
                x
                for x in remote
                if not is_full_annual_report_title(x.get("title") or "")
            ][:4]
            if remote_extra:
                remote_enriched, stats = await cninfo.enrich_with_body(
                    remote_extra, keywords=keys, limit=2
                )
                skipped_total += stats["skipped_no_text"]
                body_total += stats["with_body"]
                fetch_log.append(
                    f"{name}({code})：补充中报/IR 正文 {stats['with_body']}，"
                    f"无文本层跳过 {stats['skipped_no_text']}"
                )
                for item in remote_enriched:
                    title = item.get("title") or ""
                    ev = {
                        "kind": item.get("kind") or "filing",
                        "title": title,
                        "source": item.get("source") or "巨潮资讯",
                        "url": item.get("url") or "",
                        "published_at": item.get("published_at"),
                        "excerpt": (item.get("excerpt") or "")[:800],
                        "code": code or None,
                        "name": name,
                        "has_body": bool(item.get("has_body")),
                        "skipped_no_text": bool(item.get("skipped_no_text")),
                        "skip_reason": item.get("skip_reason") or "",
                        "supports": True,
                        "hypothesis_or_fact": "fact" if item.get("has_body") else "hypothesis",
                    }
                    filing_ev.append(ev)
                    evidence.append(ev)
                    digest.append(ev)
        elif code and local:
            src = local[0].get("source") or "本地"
            fetch_log.append(f"{name}({code})：命中{src} {len(local)} 条")
        elif not code:
            fetch_log.append(f"{name}：缺代码，跳过财报检索")

        # 业绩公开摘要走互联网（营收等），与 MD&A 正文互补
        if code:
            try:
                perf = await performance_web.fetch_performance_snippets(
                    code, name, concept=concept_name
                )
                for ev in perf:
                    filing_ev.append(ev)
                    evidence.append(ev)
                    digest.append(ev)
                if perf:
                    fetch_log.append(f"{name}({code})：互联网业绩摘要 {len(perf)} 条")
            except Exception as exc:  # noqa: BLE001
                fetch_log.append(f"{name}({code})：互联网业绩摘要失败 — {exc}")

        base = stock.get("temp_relation") or "纯市场传说"
        has_inquiry = bool(stock.get("has_inquiry"))
        usable_filings = [e for e in filing_ev if evidence_is_usable(e)]
        has_filing_body = bool(usable_filings)
        # 公告侧可用正文
        stock_ann = list(stock.get("usable_announcement_evidence") or [])
        if not stock_ann and code:
            stock_ann = [
                e
                for e in ann_ev_all
                if evidence_is_usable(e)
                and str(e.get("code") or "").zfill(6) == code
                and e.get("kind") != "inquiry"
            ]
        has_ann_body = bool(stock_ann) or int(stock.get("announcement_body_hits") or 0) > 0

        try:
            judged = await chat_json(
                prompt["system"],
                fill_template(
                    prompt["user_template"],
                    concept_name=concept_name,
                    definition=definition or "",
                    code=code or "",
                    name=name,
                    announcement_excerpts=json.dumps(
                        [
                            {
                                "title": e.get("title"),
                                "excerpt": (e.get("excerpt") or "")[:280],
                                "url": e.get("url"),
                                "published_at": e.get("published_at"),
                                "has_body": e.get("has_body"),
                            }
                            for e in stock_ann[:6]
                        ]
                        or [
                            {
                                "hits": stock.get("announcement_hits"),
                                "body_hits": stock.get("announcement_body_hits"),
                                "note": stock.get("note"),
                                "temp": base,
                            }
                        ],
                        ensure_ascii=False,
                    ),
                    filing_excerpts=json.dumps(
                        [
                            {
                                "title": e["title"],
                                "excerpt": (e.get("excerpt") or "")[:300],
                                "url": e.get("url"),
                                "has_body": e.get("has_body"),
                            }
                            for e in usable_filings[:8]
                        ],
                        ensure_ascii=False,
                    ),
                    has_inquiry=has_inquiry,
                ),
            )
            if not isinstance(judged, dict):
                raise LLMError(f"关系裁判返回非对象: {type(judged).__name__}")
            relation = judged.get("relation") or base
            if relation not in RELATIONS_RANK:
                relation = base
            reason = judged.get("reason") or ""
        except LLMError as exc:
            relation = base
            reason = f"关系裁判 LLM 不可用，沿用公告临时档：{exc}"

        relation, clamp_note = clamp_relation(
            relation,
            has_announcement_body=has_ann_body,
            has_filing_body=has_filing_body,
            has_inquiry=has_inquiry,
        )
        if clamp_note:
            reason = f"{reason}（{clamp_note}）" if reason else clamp_note

        finals.append(
            {
                "code": code or "",
                "name": name,
                "relation": relation,
                "reason": reason,
                "has_inquiry": has_inquiry,
                "chain_role": stock.get("chain_role"),
                "chain_layer": stock.get("chain_layer"),
                "has_filing_body": has_filing_body,
                "has_announcement_body": has_ann_body,
            }
        )

    fetch_log.append(f"合计：财报正文 {body_total} 条，无文本层跳过 {skipped_total} 条")
    return {
        "stocks": finals,
        "evidence": evidence,
        "digest": digest,
        "fetch_log": fetch_log,
        "stats": {"with_body": body_total, "skipped_no_text": skipped_total},
    }

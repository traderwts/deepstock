from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..config import LOCAL_FILINGS_DIR, MDA_CLEAN_DIR, ROOT
from . import annual_store, mda_clean


def _roots() -> list[Path]:
    roots: list[Path] = [MDA_CLEAN_DIR, annual_store.ANNUAL_TEXT_DIR]
    if LOCAL_FILINGS_DIR:
        p = Path(LOCAL_FILINGS_DIR)
        if p.exists():
            roots.append(p)
    desktop = Path.home() / "Desktop"
    for cand in [
        desktop / "基本面",
        desktop / "量化交易路" / "07_基本面agent数据",
        ROOT / "backend" / "data" / "annual_text",
        ROOT / "backend" / "data" / "mda_clean",
    ]:
        if cand.exists() and cand not in roots:
            roots.append(cand)
    return roots


def find_local_filings(code: str, *, limit: int = 6) -> list[dict[str, Any]]:
    """优先清洗 MD&A txt，其次本地年报文本库；不做 OCR。"""
    code = re.sub(r"\D", "", code)[:6]
    hits: list[dict[str, Any]] = []

    cleaned = mda_clean.find_mda_clean(code)
    if cleaned and cleaned.get("has_body"):
        hits.append(cleaned)

    annual = annual_store.load_annual_text(code)
    if annual and annual.get("has_body"):
        hits.append(annual)

    patterns = [f"*{code}*", f"*{code}-*", f"*{code}_*"]
    for root in _roots():
        if root == annual_store.ANNUAL_TEXT_DIR:
            continue
        for pat in patterns:
            for path in root.rglob(pat):
                if not path.is_file():
                    continue
                if path.suffix.lower() not in {".md", ".txt", ".json"}:
                    continue
                try:
                    excerpt = path.read_text(encoding="utf-8", errors="ignore")[:1200]
                except Exception:  # noqa: BLE001
                    excerpt = ""
                hits.append(
                    {
                        "title": path.name,
                        "url": path.as_uri(),
                        "source": "本地抽取包",
                        "kind": "filing" if "报" in path.name else "ir",
                        "published_at": None,
                        "excerpt": excerpt or path.name,
                        "code": code,
                        "has_body": bool(excerpt) and len(excerpt) > 80,
                        "hypothesis_or_fact": "fact",
                    }
                )
                if len(hits) >= limit:
                    return hits
    return hits[:limit]


async def search_cninfo_filings(code: str, concept_keywords: list[str]) -> list[dict[str, Any]]:
    """从巨潮找年报/中报/IR；正文由 enrich 步骤抽取。"""
    from .cninfo import is_full_annual_report_title, search_announcements

    keys = ["年度报告", "半年度报告", "季度报告", "投资者关系", "业绩预告", "业绩快报", "招股"]
    keys = list(dict.fromkeys(keys + [k for k in concept_keywords if k]))
    seen: dict[str, dict[str, Any]] = {}
    queries = [
        {"keyword": "", "category": "category_ndbg_szsh"},
        {"keyword": "投资者关系", "category": ""},
        {"keyword": "半年度报告", "category": ""},
        {"keyword": "", "category": ""},
    ]
    for opts in queries:
        anns = await search_announcements(
            code,
            keyword=opts["keyword"],
            page_size=40,
            category=opts["category"],
        )
        for ann in anns:
            if ann.get("error"):
                continue
            title = (ann.get("title") or "").replace("<em>", "").replace("</em>", "")
            if not any(k in title for k in keys) and not is_full_annual_report_title(title):
                continue
            kind = "ir" if "投资者关系" in title else "filing"
            key = ann.get("url") or title
            if key in seen:
                continue
            seen[key] = {
                **ann,
                "title": title,
                "kind": kind,
                "excerpt": title,
                "hypothesis_or_fact": "fact",
            }
        if len(seen) >= 12:
            break
    items = list(seen.values())

    def _rank(x: dict[str, Any]) -> tuple[int, str]:
        t = x.get("title") or ""
        if is_full_annual_report_title(t):
            return (0, t)
        if "半年度报告" in t and "摘要" not in t and "英文" not in t:
            return (1, t)
        if "投资者关系" in t:
            return (2, t)
        return (3, t)

    items.sort(key=_rank)
    return items[:12]
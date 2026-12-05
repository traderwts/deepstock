"""年报慢同步：下 PDF → 抽文本 → 立刻删 PDF，只留 annual_text。"""
from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from .annual_store import TMP_PDF_DIR, list_cached_codes, load_annual_text, save_annual_text
from .cninfo import is_full_annual_report_title, search_announcements
from .pdf_text import extract_pdf_text

# 流水线内单只补库也要慢，避免和公告下载叠在一起被卡
_SYNC_GAP = 4.0
_last_sync = 0.0


def _year_from_title(title: str) -> str:
    m = re.search(r"(20\d{2})\s*年\s*年度报告", title) or re.search(r"(20\d{2})", title)
    return m.group(1) if m else "unknown"


async def _pace() -> None:
    global _last_sync
    loop = asyncio.get_event_loop()
    now = loop.time()
    wait = _SYNC_GAP - (now - _last_sync)
    if wait > 0:
        await asyncio.sleep(wait)
    _last_sync = loop.time()


async def fetch_latest_annual_meta(code: str) -> dict[str, Any] | None:
    attempts = [
        {"keyword": "", "category": "category_ndbg_szsh"},
        {"keyword": "年度报告", "category": ""},
        {"keyword": "", "category": ""},
    ]
    candidates: list[dict[str, Any]] = []
    for opts in attempts:
        anns = await search_announcements(
            code,
            keyword=opts["keyword"],
            page_size=40,
            category=opts["category"],
        )
        for a in anns:
            if a.get("error"):
                continue
            t = (a.get("title") or "").replace("<em>", "").replace("</em>", "")
            if not is_full_annual_report_title(t):
                continue
            candidates.append({**a, "title": t})
        if candidates:
            break
    if not candidates:
        return None
    candidates.sort(key=lambda x: _year_from_title(x["title"]), reverse=True)
    return candidates[0]


async def sync_one_annual(
    code: str,
    name: str = "",
    *,
    client: httpx.AsyncClient | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """同步一只最新完整年报。成功则本地有文本；PDF 不保留。"""
    code = re.sub(r"\D", "", code)[:6]
    if len(code) != 6:
        return {"code": code, "ok": False, "reason": "代码无效"}
    if not force and code in list_cached_codes():
        local = load_annual_text(code)
        if local and local.get("has_body"):
            return {
                "code": code,
                "ok": True,
                "cached": True,
                "chars": len(local.get("full_text") or ""),
                "title": local.get("title"),
            }

    await _pace()
    meta = await fetch_latest_annual_meta(code)
    if not meta or not meta.get("url"):
        return {"code": code, "ok": False, "reason": "未找到年报条目"}

    title = meta["title"]
    url = meta["url"]
    year = _year_from_title(title)
    pdf_path = TMP_PDF_DIR / f"{code}_{year}.pdf"
    owns = client is None
    client = client or httpx.AsyncClient(timeout=90.0, follow_redirects=True)

    try:
        r = await client.get(url)
        r.raise_for_status()
        pdf_path.write_bytes(r.content)
        extracted = extract_pdf_text(
            r.content,
            max_chars=80000,
            max_pages=80,
            focus_page_limit=16,
        )
        if extracted.get("skipped_no_text") or not extracted.get("text"):
            save_annual_text(
                code=code,
                name=name or code,
                title=title,
                year=year,
                url=url,
                text="",
                skipped=True,
                skip_reason=extracted.get("reason") or "无文本层",
            )
            return {
                "code": code,
                "ok": False,
                "reason": extracted.get("reason") or "无文本层",
                "title": title,
            }

        save_annual_text(
            code=code,
            name=name or code,
            title=title,
            year=year,
            url=url,
            text=extracted["text"] or "",
            skipped=False,
        )
        return {
            "code": code,
            "ok": True,
            "cached": False,
            "title": title,
            "year": year,
            "chars": extracted.get("chars") or 0,
        }
    except Exception as exc:  # noqa: BLE001
        return {"code": code, "ok": False, "reason": str(exc), "title": title}
    finally:
        if pdf_path.exists():
            try:
                pdf_path.unlink()
            except OSError:
                pass
        if owns:
            await client.aclose()


async def ensure_annual_text(code: str, name: str = "") -> dict[str, Any]:
    """流水线用：本地有正文直接返回；否则慢同步一只。"""
    code = re.sub(r"\D", "", code)[:6]
    local = load_annual_text(code) if code else None
    if local and local.get("has_body"):
        return {"ok": True, "cached": True, "item": local, "sync": None}
    sync = await sync_one_annual(code, name)
    local2 = load_annual_text(code) if sync.get("ok") else None
    return {
        "ok": bool(local2 and local2.get("has_body")),
        "cached": False,
        "item": local2,
        "sync": sync,
    }

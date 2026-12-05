from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

from ..config import ANNOUNCEMENT_KEYWORDS, INQUIRY_KEYWORDS, ROOT
from .pdf_text import extract_pdf_text, pick_excerpt

QUERY_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
# 巨潮 szse_stock.json 实际覆盖深/沪/北多数 A 股；bj 作补充
STOCK_JSON_URLS = [
    "https://www.cninfo.com.cn/new/data/szse_stock.json",
    "https://www.cninfo.com.cn/new/data/bj_stock.json",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ConceptSearcher/0.1)",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://www.cninfo.com.cn/new/commonUrl/pageOfSearch?url=disclosure/list/search",
    "Origin": "https://www.cninfo.com.cn",
}
# 巨潮较敏感：请求间隔拉长，避免封 IP / 空结果
_MIN_INTERVAL = 2.8
_last = 0.0
_ORG_CACHE: dict[str, str] = {}
_NAME_CACHE: dict[str, str] = {}  # 简称/全称 → 6位代码
_ORG_CACHE_TS = 0.0
_ORG_CACHE_PATH = ROOT / "backend" / "data" / "cache" / "cninfo_org_ids.json"
_NAME_CACHE_PATH = ROOT / "backend" / "data" / "cache" / "cninfo_name_codes.json"


async def _throttle() -> None:
    global _last
    loop = asyncio.get_event_loop()
    now = loop.time()
    wait = _MIN_INTERVAL - (now - _last)
    if wait > 0:
        await asyncio.sleep(wait)
    _last = loop.time()


def _market_plate(code: str) -> tuple[str, str]:
    code = code.zfill(6)
    if code.startswith(("0", "3")):
        return "sz", "szse"
    if code.startswith(("4", "8")):
        return "bj", "bj"
    return "sh", "sse"


async def _ensure_stock_maps(
    client: httpx.AsyncClient | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """返回 (code->orgId, name->code)。巨潮 stock 字段必须是 code,orgId。"""
    global _ORG_CACHE, _NAME_CACHE, _ORG_CACHE_TS
    now = time.time()
    if _ORG_CACHE and _NAME_CACHE and now - _ORG_CACHE_TS < 86400:
        return _ORG_CACHE, _NAME_CACHE
    if (
        _ORG_CACHE_PATH.exists()
        and _NAME_CACHE_PATH.exists()
        and now - _ORG_CACHE_PATH.stat().st_mtime < 86400 * 7
    ):
        try:
            _ORG_CACHE = json.loads(_ORG_CACHE_PATH.read_text(encoding="utf-8"))
            _NAME_CACHE = json.loads(_NAME_CACHE_PATH.read_text(encoding="utf-8"))
            _ORG_CACHE_TS = now
            if _ORG_CACHE and _NAME_CACHE:
                return _ORG_CACHE, _NAME_CACHE
        except Exception:  # noqa: BLE001
            pass

    mapping: dict[str, str] = {}
    names: dict[str, str] = {}
    owns = client is None
    client = client or httpx.AsyncClient(timeout=60.0, headers=HEADERS, follow_redirects=True)
    try:
        for url in STOCK_JSON_URLS:
            try:
                await _throttle()
                r = await client.get(url)
                if r.status_code >= 400:
                    continue
                payload = r.json()
                rows = payload.get("stockList") if isinstance(payload, dict) else payload
                for row in rows or []:
                    code = str(row.get("code") or "").zfill(6)
                    org = str(row.get("orgId") or "")
                    zwjc = str(row.get("zwjc") or "").strip()
                    if len(code) == 6 and org and code not in mapping:
                        mapping[code] = org
                    if len(code) == 6 and zwjc and zwjc not in names:
                        names[zwjc] = code
            except Exception:  # noqa: BLE001
                continue
    finally:
        if owns:
            await client.aclose()

    if mapping:
        _ORG_CACHE = mapping
        _NAME_CACHE = names
        _ORG_CACHE_TS = now
        _ORG_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _ORG_CACHE_PATH.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
        _NAME_CACHE_PATH.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    return _ORG_CACHE, _NAME_CACHE


async def _ensure_org_map(client: httpx.AsyncClient | None = None) -> dict[str, str]:
    org_map, _ = await _ensure_stock_maps(client)
    return org_map


async def resolve_stock_param(code: str, client: httpx.AsyncClient | None = None) -> str:
    code = re.sub(r"\D", "", code)[:6]
    org_map = await _ensure_org_map(client)
    org = org_map.get(code)
    return f"{code},{org}" if org else code


async def resolve_name_to_code(name: str, client: httpx.AsyncClient | None = None) -> str:
    """公司简称 → 6 位代码。精确匹配优先，其次唯一包含匹配。"""
    name = (name or "").strip()
    if not name:
        return ""
    # 已是代码
    digits = re.sub(r"\D", "", name)
    if len(digits) == 6:
        return digits
    _, names = await _ensure_stock_maps(client)
    if name in names:
        return names[name]
    # 去常见后缀再试
    for suf in ("股份", "集团", "科技", "有限公司", "公司"):
        if name.endswith(suf) and name[: -len(suf)] in names:
            return names[name[: -len(suf)]]
    hits = [code for n, code in names.items() if name in n or n in name]
    if len(hits) == 1:
        return hits[0]
    return ""


async def enrich_candidates_with_codes(
    candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """给缺代码的候选补 6 位代码，便于巨潮/年报检索。"""
    _, names = await _ensure_stock_maps()
    out: list[dict[str, Any]] = []
    for s in candidates:
        item = dict(s)
        code = re.sub(r"\D", "", str(item.get("code") or ""))
        name = (item.get("name") or "").strip()
        if len(code) != 6 and name:
            code = names.get(name) or await resolve_name_to_code(name)
        if len(code) == 6:
            item["code"] = code
            if not (item.get("name") or "").strip():
                for n, c in names.items():
                    if c == code:
                        item["name"] = n
                        break
        out.append(item)
    return out


def _normalize_ann(ann: dict[str, Any], code: str) -> dict[str, Any]:
    title = ann.get("announcementTitle") or ann.get("title") or ""
    adj_url = ann.get("adjunctUrl") or ""
    pdf_url = ann.get("url") or (f"http://static.cninfo.com.cn/{adj_url}" if adj_url else "")
    published = ann.get("published_at")
    if published is None:
        t = ann.get("announcementTime")
        if isinstance(t, str):
            published = t[:10]
        elif isinstance(t, (int, float)):
            # 毫秒时间戳
            try:
                import datetime as dt

                published = dt.datetime.utcfromtimestamp(t / 1000).strftime("%Y-%m-%d")
            except Exception:  # noqa: BLE001
                published = None
    return {
        "title": title,
        "url": pdf_url,
        "published_at": published,
        "source": "巨潮资讯",
        "kind": "inquiry" if any(k in title for k in INQUIRY_KEYWORDS) else "announcement",
        "code": code,
        "excerpt": title,
        "is_inquiry": any(k in title for k in INQUIRY_KEYWORDS),
        "has_body": False,
        "skipped_no_text": False,
        "skip_reason": "",
    }


async def search_announcements(
    code: str,
    *,
    keyword: str = "",
    page_size: int = 20,
    category: str = "",
) -> list[dict[str, Any]]:
    """按股票代码检索巨潮公告列表（必须绑定 orgId，禁止全市场串搜）。"""
    code = re.sub(r"\D", "", code)[:6]
    if len(code) != 6:
        return []
    plate, column = _market_plate(code)
    data = None
    last_err = ""
    try:
        async with httpx.AsyncClient(timeout=30.0, headers=HEADERS, follow_redirects=True) as client:
            stock_param = await resolve_stock_param(code, client)
            form = {
                "pageNum": "1",
                "pageSize": str(page_size),
                "column": column,
                "tabName": "fulltext",
                "plate": plate,
                "stock": stock_param,
                "searchkey": keyword,
                "secid": "",
                "category": category,
                "trade": "",
                "seDate": "",
                "sortName": "",
                "sortType": "",
                "isHLtitle": "true",
            }
            await _throttle()
            r = await client.post(QUERY_URL, data=form)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return [{"title": "巨潮检索失败", "error": True, "excerpt": str(exc), "code": code}]
    if data is None:
        return [{"title": "巨潮检索失败", "error": True, "excerpt": last_err or "无响应", "code": code}]

    rows = []
    for ann in data.get("announcements") or []:
        # 二次校验，防止偶发串票
        sec = str(ann.get("secCode") or "").zfill(6)
        if sec and sec != code:
            continue
        rows.append(_normalize_ann(ann, code))
    return rows


def is_full_annual_report_title(title: str) -> bool:
    """真正的完整年报正文标题（排除摘要/英文/更正/半年度等）。"""
    t = (title or "").replace("<em>", "").replace("</em>", "")
    if "年度报告" not in t:
        return False
    reject = (
        "半年度",
        "一季度",
        "三季度",
        "季度报告",
        "摘要",
        "英文",
        "更正",
        "补充",
        "修订",
        "已取消",
        "问询",
        "回复",
        "制度",
        "工作制度",
        "提示性",
        "取消",
    )
    if any(x in t for x in reject):
        return False
    # 典型：2025年年度报告 / XX公司2025年年度报告
    return bool(re.search(r"20\d{2}\s*年\s*年度报告", t)) or t.strip().endswith("年度报告")


async def filter_relevant_announcements(
    code: str,
    concept_keywords: list[str],
) -> dict[str, Any]:
    """按概念关键词多次检索 + 类别关键词本地过滤；问询函单列。"""
    concept_keywords = [k for k in concept_keywords if k and str(k).strip()]
    # 控制频率：空搜 + 主词 + 至多 1 个别名，避免多票名单卡死在巨潮
    search_terms = [""]
    for k in concept_keywords[:2]:
        if k not in search_terms:
            search_terms.append(k)
    by_url: dict[str, dict[str, Any]] = {}
    raw_error = None

    for term in search_terms:
        anns = await search_announcements(code, keyword=term, page_size=30)
        for ann in anns:
            if ann.get("error"):
                raw_error = ann.get("excerpt") or ann.get("title")
                continue
            key = ann.get("url") or ann.get("title") or ""
            if key and key not in by_url:
                by_url[key] = ann

    all_list = list(by_url.values())
    keys = list(dict.fromkeys(ANNOUNCEMENT_KEYWORDS + concept_keywords))
    matched: list[dict[str, Any]] = []
    for ann in all_list:
        title = ann.get("title") or ""
        if any(k in title for k in INQUIRY_KEYWORDS):
            matched.append(ann)
        elif any(k in title for k in keys):
            matched.append(ann)

    if not any(not a.get("is_inquiry") for a in matched):
        for ann in all_list:
            if ann.get("is_inquiry"):
                continue
            matched.append({**ann, "excerpt": f"（宽召回标题）{ann.get('title')}"})
            if len([a for a in matched if not a.get("is_inquiry")]) >= 8:
                break

    inquiries = [a for a in matched if a.get("is_inquiry")]
    normal = [a for a in matched if not a.get("is_inquiry")]
    return {
        "announcements": normal[:12],
        "inquiries": inquiries[:8],
        "raw_error": raw_error,
    }


async def fetch_document_text(
    url: str,
    *,
    keywords: list[str] | None = None,
    max_chars: int = 5000,
) -> dict[str, Any]:
    """拉取附件并提取文本层。返回 text/skipped_no_text/reason/excerpt。"""
    if not url:
        return {
            "text": None,
            "excerpt": "",
            "skipped_no_text": True,
            "reason": "无附件链接",
            "chars": 0,
        }
    await _throttle()
    try:
        async with httpx.AsyncClient(timeout=45.0, headers=HEADERS, follow_redirects=True) as client:
            r = await client.get(url)
            if r.status_code >= 400:
                return {
                    "text": None,
                    "excerpt": "",
                    "skipped_no_text": True,
                    "reason": f"HTTP {r.status_code}",
                    "chars": 0,
                }
            ctype = r.headers.get("content-type", "")
            raw = r.content
            if "html" in ctype or url.endswith((".html", ".htm", ".txt")):
                text = re.sub(r"<[^>]+>", " ", r.text)
                text = re.sub(r"\s+", " ", text).strip()
                if len(text) < 40:
                    return {
                        "text": None,
                        "excerpt": "",
                        "skipped_no_text": True,
                        "reason": "HTML/文本过短",
                        "chars": len(text),
                    }
                excerpt = pick_excerpt(text, keywords or [], max_len=480)
                return {
                    "text": text[:max_chars],
                    "excerpt": excerpt,
                    "skipped_no_text": False,
                    "reason": "",
                    "chars": len(text),
                }
            if "pdf" in ctype or url.lower().endswith(".pdf") or b"%PDF" in raw[:16]:
                result = extract_pdf_text(raw, max_chars=max_chars)
                if result.get("skipped_no_text") or not result.get("text"):
                    return {
                        "text": None,
                        "excerpt": "",
                        "skipped_no_text": True,
                        "reason": result.get("reason") or "无文本层",
                        "chars": result.get("chars") or 0,
                    }
                text = result["text"] or ""
                excerpt = pick_excerpt(text, keywords or [], max_len=480)
                return {
                    "text": text,
                    "excerpt": excerpt,
                    "skipped_no_text": False,
                    "reason": "",
                    "chars": len(text),
                }
            return {
                "text": None,
                "excerpt": "",
                "skipped_no_text": True,
                "reason": f"不支持的类型: {ctype}",
                "chars": 0,
            }
    except Exception as exc:  # noqa: BLE001
        return {
            "text": None,
            "excerpt": "",
            "skipped_no_text": True,
            "reason": str(exc),
            "chars": 0,
        }


async def enrich_with_body(
    items: list[dict[str, Any]],
    *,
    keywords: list[str] | None = None,
    limit: int = 6,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """为公告/财报条目补充正文摘句；统计跳过数。"""
    stats = {"fetched": 0, "with_body": 0, "skipped_no_text": 0}
    out: list[dict[str, Any]] = []
    for idx, ann in enumerate(items[:limit]):
        stats["fetched"] += 1
        url = ann.get("url") or ""
        body = await fetch_document_text(url, keywords=keywords)
        # 正文 PDF 再额外喘口气，避免连续拉附件被卡
        if idx < limit - 1:
            await asyncio.sleep(1.5)
        row = {**ann}
        if body.get("skipped_no_text") or not body.get("excerpt"):
            stats["skipped_no_text"] += 1
            row["has_body"] = False
            row["skipped_no_text"] = True
            row["skip_reason"] = body.get("reason") or "无文本层"
            # 保留标题作为可见信息，但不假装读过正文
            if not row.get("excerpt") or row["excerpt"] == row.get("title"):
                row["excerpt"] = f"[仅标题] {row.get('title') or ''}（{row['skip_reason']}）"
        else:
            stats["with_body"] += 1
            row["has_body"] = True
            row["skipped_no_text"] = False
            row["skip_reason"] = ""
            row["excerpt"] = body["excerpt"]
            row["body_chars"] = body.get("chars") or 0
        out.append(row)
    # 超出 limit 的只保留标题
    for ann in items[limit:]:
        out.append(
            {
                **ann,
                "has_body": False,
                "skipped_no_text": False,
                "skip_reason": "本轮未下载正文（控制频率）",
                "excerpt": f"[仅标题] {ann.get('title') or ''}",
            }
        )
    return out, stats


# 兼容旧名
async def fetch_announcement_text(url: str, *, max_chars: int = 4000) -> str | None:
    body = await fetch_document_text(url, max_chars=max_chars)
    return body.get("text")
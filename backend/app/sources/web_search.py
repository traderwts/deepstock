from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; ConceptSearcher/0.1; +local-research; rate-limited)"
    )
}


def _normalize_hit(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": (item.get("title") or "")[:200],
        "url": item.get("url") or "",
        "snippet": (item.get("snippet") or "")[:500],
        "source": item.get("source") or "web",
        "kind": item.get("kind") or "web",
        "query": item.get("query") or "",
    }


async def _search_duckduckgo(client: httpx.AsyncClient, query: str, *, limit: int) -> list[dict[str, Any]]:
    url = f"https://html.duckduckgo.com/html/?q={quote(query)}"
    r = await client.get(url)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "lxml")
    results: list[dict[str, Any]] = []
    for item in soup.select(".result")[:limit]:
        a = item.select_one("a.result__a")
        sn = item.select_one(".result__snippet")
        if not a:
            continue
        results.append(
            _normalize_hit(
                {
                    "title": a.get_text(" ", strip=True),
                    "url": a.get("href") or "",
                    "snippet": sn.get_text(" ", strip=True) if sn else "",
                    "source": "duckduckgo",
                    "kind": "web",
                    "query": query,
                }
            )
        )
    return results


async def _search_bing(client: httpx.AsyncClient, query: str, *, limit: int) -> list[dict[str, Any]]:
    """国内可达性补强：Bing HTML。失败由上层吞掉。"""
    url = f"https://cn.bing.com/search?q={quote(query)}&setlang=zh-CN"
    r = await client.get(url)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "lxml")
    results: list[dict[str, Any]] = []
    for item in soup.select("li.b_algo")[:limit]:
        a = item.select_one("h2 a")
        sn = item.select_one(".b_caption p") or item.select_one("p")
        if not a:
            continue
        results.append(
            _normalize_hit(
                {
                    "title": a.get_text(" ", strip=True),
                    "url": a.get("href") or "",
                    "snippet": sn.get_text(" ", strip=True) if sn else "",
                    "source": "bing",
                    "kind": "web",
                    "query": query,
                }
            )
        )
    return results


async def search_web(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    """单查询网页检索：先 DDG，空结果再试 Bing。失败返回带 error 的一条，不编造内容。"""
    q = (query or "").strip()
    if not q:
        return []
    # 概念股语境词：已含则不再叠
    search_q = q if any(x in q for x in ("概念", "A股", "产业链", "龙头")) else f"{q} 概念股 A股"
    errors: list[str] = []
    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True, headers=HEADERS) as client:
        for fn in (_search_duckduckgo, _search_bing):
            try:
                hits = await fn(client, search_q, limit=limit)
                if hits:
                    return hits
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{fn.__name__}: {exc}")
    return [
        {
            "title": "网页检索失败",
            "url": "",
            "snippet": "；".join(errors) or "无结果",
            "source": "web",
            "kind": "web",
            "error": True,
            "query": search_q,
        }
    ]


async def search_web_multi(
    queries: list[str],
    *,
    per_query: int = 5,
    max_total: int = 24,
) -> list[dict[str, Any]]:
    """多查询并行检索，按 URL/标题去重。"""
    cleaned: list[str] = []
    seen_q: set[str] = set()
    for q in queries:
        t = (q or "").strip()
        if not t or t in seen_q:
            continue
        seen_q.add(t)
        cleaned.append(t)
    if not cleaned:
        return []

    async def _one(q: str) -> list[dict[str, Any]]:
        return await search_web(q, limit=per_query)

    batches = await asyncio.gather(*[_one(q) for q in cleaned], return_exceptions=True)
    merged: list[dict[str, Any]] = []
    seen_key: set[str] = set()
    errors: list[dict[str, Any]] = []
    for batch in batches:
        if isinstance(batch, Exception):
            errors.append(
                {
                    "title": "网页检索失败",
                    "url": "",
                    "snippet": str(batch),
                    "source": "web",
                    "kind": "web",
                    "error": True,
                }
            )
            continue
        for hit in batch:
            if hit.get("error"):
                errors.append(hit)
                continue
            key = (hit.get("url") or "").strip() or (hit.get("title") or "").strip()
            if not key or key in seen_key:
                continue
            seen_key.add(key)
            merged.append(hit)
            if len(merged) >= max_total:
                return merged
    if not merged and errors:
        return errors[:3]
    return merged


def guess_stock_mentions(text: str) -> list[dict[str, str]]:
    """从文本粗提公司名：优先带常见后缀；无后缀的短名宁缺毋滥（龙头簇靠扩写补）。"""
    from ..services.stock_name_filter import COMPANY_SUFFIXES, is_plausible_stock_name

    text = text or ""
    names: set[str] = set()
    # 带后缀：在后缀处向前取 2–4 字词根，用 plausibility 筛掉「布局工业软件」
    for suf in COMPANY_SUFFIXES:
        for m in re.finditer(re.escape(suf), text):
            for stem_len in (2, 3, 4):
                start = m.start() - stem_len
                if start < 0:
                    continue
                cand = text[start : m.end()]
                if is_plausible_stock_name(cand):
                    names.add(cand)
                    break
    # 市场常用无后缀简称：仅当两侧是顿号/逗号分隔时才收
    for n in re.findall(
        r"(?:^|[、，,/（(\s])([\u4e00-\u9fff]{2,4})(?=[、，,/）)\s]|$)",
        text,
    ):
        if n.endswith(("概念", "板块", "行业", "主题", "龙头", "公司", "信息", "软件")):
            continue
        # 排除明显非公司词
        if n in {
            "近日",
            "清晰",
            "相关",
            "国产",
            "替代",
            "算力",
            "芯片",
            "上游",
            "中游",
            "下游",
            "市场",
            "投资",
            "公告",
            "年报",
            "中报",
            "东财",
            "同花顺",
            "A股",
            "概念股",
            "产业链",
            "配套",
            "交换",
            "服务器",
            "一体机",
            "液冷",
            "数据",
            "中心",
            "公开",
            "上市",
            "布局",
            "关注",
            "部分",
        }:
            continue
        if is_plausible_stock_name(n):
            names.add(n)
    return [
        {"code": "", "name": n, "note": "网页提及", "from": "web"}
        for n in list(names)[:20]
        if is_plausible_stock_name(n)
    ]

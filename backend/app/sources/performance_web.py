from __future__ import annotations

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


async def fetch_performance_snippets(
    code: str,
    name: str = "",
    *,
    concept: str = "",
) -> list[dict[str, Any]]:
    """互联网业绩快查：营收/净利等公开摘要。失败返回空，不编造。"""
    code = re.sub(r"\D", "", code or "")[:6]
    label = name or code
    if len(code) != 6:
        return []

    queries = [
        f"{label} {code} 营业收入 净利润",
        f"{label} 年报 营收 同比增长",
    ]
    if concept:
        queries.append(f"{label} {concept} 业务 收入占比")

    out: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=HEADERS) as client:
        for q in queries[:2]:
            url = f"https://cn.bing.com/search?q={quote(q)}&setlang=zh-CN"
            try:
                r = await client.get(url)
                if r.status_code >= 400:
                    continue
                soup = BeautifulSoup(r.text, "lxml")
                for item in soup.select("li.b_algo")[:4]:
                    a = item.select_one("h2 a")
                    sn = item.select_one(".b_caption p") or item.select_one("p")
                    if not a:
                        continue
                    title = a.get_text(" ", strip=True)
                    snippet = sn.get_text(" ", strip=True) if sn else ""
                    blob = f"{title} {snippet}"
                    if not any(k in blob for k in ("营收", "收入", "净利", "同比", "年报", "业绩")):
                        continue
                    out.append(
                        {
                            "kind": "web",
                            "title": title[:160],
                            "url": a.get("href") or "",
                            "source": "互联网业绩摘要",
                            "excerpt": snippet[:400] or title,
                            "code": code,
                            "name": label,
                            "has_body": True,
                            "supports": True,
                            "hypothesis_or_fact": "hypothesis",
                        }
                    )
            except Exception:  # noqa: BLE001
                continue
            if len(out) >= 4:
                break
    # 去重
    seen: set[str] = set()
    uniq: list[dict[str, Any]] = []
    for e in out:
        key = e.get("url") or e.get("title") or ""
        if key in seen:
            continue
        seen.add(key)
        uniq.append(e)
    return uniq[:4]

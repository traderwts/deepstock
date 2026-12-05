from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; ConceptSearcher/0.1; +local-research; rate-limited)"
    ),
    "Referer": "https://so.eastmoney.com/",
}


async def search_concept_hints(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    """东财概念名软检索（联想接口）。失败返回空列表或带 error 的一条，不编造成分股。"""
    q = (query or "").strip()
    if not q:
        return []
    url = (
        "https://searchapi.eastmoney.com/api/suggest/get"
        f"?input={quote(q)}&type=14&token=D43BF785C67F17AEA3CA980936BD09A5"
    )
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=HEADERS) as client:
            r = await client.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return [
            {
                "title": "东财概念联想失败",
                "url": "https://so.eastmoney.com/",
                "excerpt": str(exc),
                "source": "东方财富",
                "kind": "web",
                "error": True,
            }
        ]

    # 兼容 QuotationCodeTable / SuggestResult 多种壳
    rows: list[Any] = []
    if isinstance(data, dict):
        for key in ("QuotationCodeTable", "SuggestResult", "Data", "data"):
            block = data.get(key)
            if isinstance(block, dict):
                inner = block.get("Data") or block.get("data") or block.get("SuggestResult")
                if isinstance(inner, list):
                    rows = inner
                    break
            elif isinstance(block, list):
                rows = block
                break

    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = (
            row.get("Name")
            or row.get("name")
            or row.get("CodeName")
            or row.get("SecurityName")
            or ""
        ).strip()
        code = str(row.get("Code") or row.get("code") or row.get("SecurityCode") or "").strip()
        if not name:
            continue
        out.append(
            {
                "title": f"东财概念联想：{name}",
                "url": f"https://so.eastmoney.com/web/s?keyword={quote(name)}",
                "excerpt": f"名称={name}；代码={code or '—'}（仅概念名线索，成分股未校验）",
                "source": "东方财富",
                "kind": "web",
                "hypothesis_or_fact": "hypothesis",
                "concept_name": name,
                "concept_code": code,
            }
        )
        if len(out) >= limit:
            break
    return out

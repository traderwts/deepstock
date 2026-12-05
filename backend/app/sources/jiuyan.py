from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx
from bs4 import BeautifulSoup

# 韭研公社公开页。遵守频率限制，只存摘句与链接，不整站镜像。
BASE = "https://www.jiuyangongshe.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ConceptSearcher/0.1; local research)",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
_MIN_INTERVAL = 1.6
_last_ts = 0.0


async def _throttle() -> None:
    global _last_ts
    now = asyncio.get_event_loop().time()
    wait = _MIN_INTERVAL - (now - _last_ts)
    if wait > 0:
        await asyncio.sleep(wait)
    _last_ts = asyncio.get_event_loop().time()


async def fetch_hot_articles(*, limit: int = 12) -> list[dict[str, Any]]:
    """抓取韭研公社首页/热门列表中的标题与摘要。失败时明确返回 error。"""
    await _throttle()
    urls = [f"{BASE}/", f"{BASE}/Article"]
    articles: list[dict[str, Any]] = []
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True, headers=HEADERS) as client:
        for url in urls:
            try:
                await _throttle()
                r = await client.get(url)
                if r.status_code >= 400:
                    errors.append(f"{url} -> HTTP {r.status_code}")
                    continue
                soup = BeautifulSoup(r.text, "lxml")
                for a in soup.find_all("a", href=True):
                    href = a["href"]
                    title = a.get_text(" ", strip=True)
                    if not title or len(title) < 6:
                        continue
                    if not re.search(r"article|Article|/a/|/p/", href, re.I) and "jiuyangongshe" not in href:
                        # 宽松：带中文标题的站内链接也收
                        if not href.startswith("/") and BASE not in href:
                            continue
                    full = href if href.startswith("http") else f"{BASE}{href}"
                    if any(x["url"] == full for x in articles):
                        continue
                    parent_text = a.parent.get_text(" ", strip=True) if a.parent else title
                    excerpt = parent_text[:280]
                    articles.append(
                        {
                            "title": title[:120],
                            "url": full,
                            "excerpt": excerpt,
                            "source": "韭研公社",
                            "kind": "xiaozuowen",
                            "published_at": None,
                        }
                    )
                    if len(articles) >= limit:
                        return articles
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{url}: {exc}")

    if not articles:
        return [
            {
                "title": "韭研公社抓取失败",
                "url": BASE,
                "excerpt": "；".join(errors) or "无法解析列表，请稍后重试或检查网络。",
                "source": "韭研公社",
                "kind": "xiaozuowen",
                "error": True,
            }
        ]
    return articles


def extract_theme_hints(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """从标题粗提主题名（假说），交给后续流水线求证。"""
    themes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for art in articles:
        if art.get("error"):
            continue
        title = art.get("title") or ""
        # 常见模式：【主题】或「主题」或 主题：
        m = re.search(r"[【\[]([^】\]]{2,20})[】\]]", title)
        name = m.group(1) if m else None
        if not name:
            m2 = re.search(r"[「『]([^」』]{2,16})[」』]", title)
            name = m2.group(1) if m2 else None
        if not name:
            # 取前若干汉字作草稿名
            m3 = re.match(r"([\u4e00-\u9fffA-Za-z0-9]{2,12})", title)
            name = m3.group(1) if m3 else title[:10]
        name = name.strip()
        if name in seen or len(name) < 2:
            continue
        seen.add(name)
        themes.append(
            {
                "name": name,
                "definition": f"来自韭研公社舆情假说：{title}",
                "article": art,
            }
        )
    return themes[:10]
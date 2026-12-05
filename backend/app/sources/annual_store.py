from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..config import ROOT

# 只存抽取后的文本，不长期留 PDF
ANNUAL_TEXT_DIR = ROOT / "backend" / "data" / "annual_text"
ANNUAL_META_PATH = ANNUAL_TEXT_DIR / "index.jsonl"
TMP_PDF_DIR = ROOT / "backend" / "data" / "cache" / "pdf_tmp"

ANNUAL_TEXT_DIR.mkdir(parents=True, exist_ok=True)
TMP_PDF_DIR.mkdir(parents=True, exist_ok=True)


def _code(code: str) -> str:
    return re.sub(r"\D", "", code)[:6]


def text_path(code: str, year: str | None = None) -> Path:
    c = _code(code)
    if year:
        return ANNUAL_TEXT_DIR / f"{c}_{year}.md"
    # 最新：优先无年份后缀，否则取最新文件名
    latest = ANNUAL_TEXT_DIR / f"{c}_latest.md"
    if latest.exists():
        return latest
    matches = sorted(ANNUAL_TEXT_DIR.glob(f"{c}_*.md"), reverse=True)
    return matches[0] if matches else latest


def save_annual_text(
    *,
    code: str,
    name: str,
    title: str,
    year: str,
    url: str,
    text: str,
    skipped: bool = False,
    skip_reason: str = "",
) -> Path:
    c = _code(code)
    path = ANNUAL_TEXT_DIR / f"{c}_{year}.md"
    latest = ANNUAL_TEXT_DIR / f"{c}_latest.md"
    header = (
        f"# {c} {name} {year}年报文本\n\n"
        f"- title: {title}\n"
        f"- source_url: {url}\n"
        f"- skipped_no_text: {skipped}\n"
        f"- skip_reason: {skip_reason}\n\n---\n\n"
    )
    body = text if text else f"（无文本层）{skip_reason}"
    path.write_text(header + body, encoding="utf-8")
    if not skipped:
        latest.write_text(header + body, encoding="utf-8")
    with ANNUAL_META_PATH.open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "code": c,
                    "name": name,
                    "year": year,
                    "title": title,
                    "url": url,
                    "path": str(path),
                    "skipped": skipped,
                    "skip_reason": skip_reason,
                    "chars": len(text or ""),
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    return path


def _prefer_mda_excerpt(raw: str, *, max_len: int = 1200) -> str:
    """优先截取「管理层讨论与分析 / 经营情况讨论与分析」；再退回营收分部。"""
    if not raw:
        return ""
    anchors = (
        "管理层讨论与分析",
        "经营情况讨论与分析",
        "董事会报告",
        "第三节 管理层讨论与分析",
        "第四节 管理层讨论与分析",
        "主营业务分析",
    )
    for key in anchors:
        idx = raw.find(key)
        if idx >= 0:
            return raw[idx : idx + max_len]
    for key in ("营业收入", "分行业", "分产品", "主营业务", "分部"):
        idx = raw.find(key)
        if idx >= 0:
            return raw[max(0, idx - 40) : idx + 500]
    return raw[:max_len]


def load_annual_text(code: str) -> dict[str, Any] | None:
    path = text_path(code)
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8", errors="ignore")
    skipped = "skipped_no_text: True" in raw[:400]
    excerpt = _prefer_mda_excerpt(raw)
    # 全文字段也尽量把 MD&A 提前，便于下游关键词摘句
    mda = _prefer_mda_excerpt(raw, max_len=8000)
    full = mda if len(mda) > 400 else raw[:20000]
    if mda and mda not in full[:500]:
        full = (mda + "\n\n" + raw)[:20000]
    return {
        "code": _code(code),
        "path": str(path),
        "title": path.name,
        "url": path.as_uri(),
        "source": "本地年报文本库",
        "kind": "filing",
        "excerpt": excerpt[:1200],
        "full_text": full,
        "has_body": not skipped and len(raw) > 200,
        "skipped_no_text": skipped,
        "hypothesis_or_fact": "fact",
    }


def list_cached_codes() -> set[str]:
    codes: set[str] = set()
    for p in ANNUAL_TEXT_DIR.glob("*_latest.md"):
        codes.add(p.name.split("_")[0])
    return codes
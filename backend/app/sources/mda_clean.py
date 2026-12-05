from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..config import MDA_CLEAN_DIR


def _code(code: str) -> str:
    return re.sub(r"\D", "", code or "")[:6]


def find_mda_clean(code: str) -> dict[str, Any] | None:
    """读取清洗后的管理层讨论 txt。

    约定文件名（任选其一）：
    - 300750.txt
    - 300750_mda.txt
    - 300750_宁德时代_mda.txt
    - 宁德时代_300750.txt
    """
    c = _code(code)
    if len(c) != 6 or not MDA_CLEAN_DIR.exists():
        return None

    candidates: list[Path] = []
    for p in MDA_CLEAN_DIR.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in {".txt", ".md"}:
            continue
        name = p.name
        if c in name:
            candidates.append(p)
    if not candidates:
        return None

    # 优先带 mda / 管理层 字样
    def _rank(p: Path) -> tuple[int, int]:
        n = p.name.lower()
        score = 0
        if "mda" in n or "管理层" in p.name:
            score -= 10
        if p.name.startswith(c):
            score -= 5
        return (score, -p.stat().st_mtime)

    candidates.sort(key=_rank)
    path = candidates[0]
    raw = path.read_text(encoding="utf-8", errors="ignore").strip()
    if len(raw) < 40:
        return None
    return {
        "code": c,
        "path": str(path),
        "title": f"清洗MD&A · {path.name}",
        "url": path.as_uri(),
        "source": "清洗年报MD&A",
        "kind": "filing",
        "excerpt": raw[:1500],
        "full_text": raw[:30000],
        "has_body": True,
        "skipped_no_text": False,
        "hypothesis_or_fact": "fact",
    }

#!/usr/bin/env python3
"""本地定时 / 手动入口：调用同一套日报流水线。

用法（在项目根目录）:
  python scripts/daily_update.py

也可配合系统计划任务每天早上跑。Harness scheduled tasks 若不稳定，用本脚本兜底。
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import init_db  # noqa: E402
from app.pipeline.runner import run_daily_update  # noqa: E402


async def main() -> None:
    init_db()
    result = await run_daily_update()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
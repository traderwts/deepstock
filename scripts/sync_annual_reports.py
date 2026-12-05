#!/usr/bin/env python3
"""批量同步最新年报文本库：一次下一批（默认 10），抽文本，立刻删 PDF。

用法（项目根目录）:
  python scripts/sync_annual_reports.py --codes 600519,000001,002415
  python scripts/sync_annual_reports.py --codes-file codes.txt --batch-size 10

只保留 backend/data/annual_text/*.md ，不长期存 PDF。
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx

from app.sources.annual_store import list_cached_codes
from app.sources.annual_sync import sync_one_annual


async def run(
    codes: list[str],
    batch_size: int,
    skip_cached: bool,
    delay: float,
    batch_pause: float,
) -> None:
    cached = list_cached_codes() if skip_cached else set()
    pending = [c for c in codes if c not in cached]
    print(f"待处理 {len(pending)} / 输入 {len(codes)}（已缓存跳过 {len(codes) - len(pending)}）")
    print(f"节奏：每只间隔 {delay:.1f}s，每批休息 {batch_pause:.1f}s（防巨潮限流）")
    async with httpx.AsyncClient(timeout=90.0, follow_redirects=True) as client:
        for i in range(0, len(pending), batch_size):
            batch = pending[i : i + batch_size]
            print(f"\n=== batch {i // batch_size + 1}: {batch} ===")
            for j, code in enumerate(batch):
                result = await sync_one_annual(code, client=client, force=not skip_cached)
                print(result)
                if j < len(batch) - 1:
                    await asyncio.sleep(max(0.5, delay))
            if i + batch_size < len(pending):
                print(f"…批次休息 {batch_pause:.0f}s…")
                await asyncio.sleep(max(0.0, batch_pause))


def main() -> None:
    parser = argparse.ArgumentParser(description="下一批年报PDF→抽文本→删PDF（慢节奏，防封）")
    parser.add_argument("--codes", default="", help="逗号分隔股票代码")
    parser.add_argument("--codes-file", default="", help="每行一个代码")
    parser.add_argument("--batch-size", type=int, default=10, help="每批数量，默认 10")
    parser.add_argument("--delay", type=float, default=5.0, help="批内间隔秒，默认 5")
    parser.add_argument("--batch-pause", type=float, default=20.0, help="批间休息秒，默认 20")
    parser.add_argument("--skip-cached", action="store_true", default=True)
    parser.add_argument("--no-skip-cached", action="store_true")
    args = parser.parse_args()

    codes: list[str] = []
    if args.codes:
        codes.extend(re.sub(r"\D", "", c)[:6] for c in args.codes.split(",") if c.strip())
    if args.codes_file:
        for line in Path(args.codes_file).read_text(encoding="utf-8").splitlines():
            c = re.sub(r"\D", "", line)[:6]
            if len(c) == 6:
                codes.append(c)
    codes = list(dict.fromkeys([c for c in codes if len(c) == 6]))
    if not codes:
        parser.error("请提供 --codes 或 --codes-file")

    skip = False if args.no_skip_cached else args.skip_cached
    asyncio.run(run(codes, args.batch_size, skip, args.delay, args.batch_pause))


if __name__ == "__main__":
    main()

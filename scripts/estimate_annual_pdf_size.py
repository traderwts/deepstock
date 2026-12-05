import asyncio

import httpx

from app.sources.cninfo import search_announcements


async def main() -> None:
    codes = ["600519", "000001", "002415", "300750", "601318", "000858", "002594", "688981"]
    sizes: list[float] = []
    async with httpx.AsyncClient(timeout=40, follow_redirects=True) as client:
        for code in codes:
            anns = await search_announcements(code, keyword="年度报告", page_size=15)
            cand = None
            for a in anns:
                t = a.get("title") or ""
                if a.get("error"):
                    continue
                if "年度报告" in t and "摘要" not in t and "英文" not in t and "半年度" not in t:
                    cand = a
                    break
            if not cand:
                for a in anns:
                    t = a.get("title") or ""
                    if not a.get("error") and "年度报告" in t and "半年度" not in t:
                        cand = a
                        break
            if not cand:
                print(code, "no annual found")
                continue
            url = cand["url"]
            mb = None
            try:
                r = await client.head(url)
                cl = r.headers.get("content-length")
                if cl and str(cl).isdigit():
                    mb = int(cl) / 1024 / 1024
                else:
                    r = await client.get(url)
                    mb = len(r.content) / 1024 / 1024
            except Exception as exc:  # noqa: BLE001
                print(code, "err", exc)
                continue
            sizes.append(mb)
            title = (cand.get("title") or "")[:36]
            print(f"{code} | {title} | {mb:.2f} MB")

    if not sizes:
        print("no sizes")
        return
    avg = sum(sizes) / len(sizes)
    print("---")
    print(f"sample n={len(sizes)} avg={avg:.1f} MB min={min(sizes):.1f} max={max(sizes):.1f}")
    print(f"5000 * avg  ~= {5000 * avg / 1024:.1f} GB")
    print(f"5000 * 8MB  ~= {5000 * 8 / 1024:.1f} GB")
    print(f"5000 * 15MB ~= {5000 * 15 / 1024:.1f} GB")
    print(f"5000 * 25MB ~= {5000 * 25 / 1024:.1f} GB")
    print(f"text-only ~0.3-1MB each ~= {5000 * 0.3 / 1024:.1f} ~ {5000 * 1 / 1024:.1f} GB")


if __name__ == "__main__":
    asyncio.run(main())

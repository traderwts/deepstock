"""清理本地缓存，并把已完成搜索结果全量录入概念广场。"""
from __future__ import annotations

import shutil
from pathlib import Path

from app.config import CACHE_DIR, ROOT
from app.db import get_db, init_db
from app.services.plaza_persist import rebuild_plaza_from_search_runs


def clear_local_cache() -> list[str]:
    cleared: list[str] = []
    # pdf 临时、巨潮名码缓存（可重建）；不动 annual_text / mda_clean
    targets = [
        CACHE_DIR / "pdf_tmp",
        CACHE_DIR / "cninfo_name_codes.json",
        CACHE_DIR / "cninfo_org_ids.json",
    ]
    for p in targets:
        if not p.exists():
            continue
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
            p.mkdir(parents=True, exist_ok=True)
        else:
            p.unlink(missing_ok=True)
        cleared.append(str(p.relative_to(ROOT)))
    return cleared


def main() -> None:
    init_db()
    cleared = clear_local_cache()
    print("cleared_cache", cleared)
    with get_db() as conn:
        stats = rebuild_plaza_from_search_runs(conn)
        print("rebuild", stats)
        rows = conn.execute(
            "SELECT id, canonical_name, length(conclusion) AS c, "
            "(SELECT count(*) FROM concept_stocks cs WHERE cs.concept_id=concepts.id) AS stocks, "
            "(SELECT count(*) FROM concept_stocks cs WHERE cs.concept_id=concepts.id "
            " AND cs.intro_json IS NOT NULL AND cs.intro_json != '') AS intros "
            "FROM concepts ORDER BY id"
        ).fetchall()
        for r in rows:
            print(dict(r))


if __name__ == "__main__":
    main()

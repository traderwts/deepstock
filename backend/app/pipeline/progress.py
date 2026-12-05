from __future__ import annotations

import asyncio
from typing import Any

from ..db import get_db
from ..services import concept_store as store

# 深度思考可视化步骤（任意概念通用）
THINKING_STEPS: list[dict[str, Any]] = [
    {"key": "L1", "progress": 8, "label": "L1 主题语义与相关主题簇"},
    {"key": "L2", "progress": 18, "label": "L2 需求与催化"},
    {"key": "L3", "progress": 30, "label": "L3 产业链结构"},
    {"key": "L4", "progress": 42, "label": "L4 竞争格局"},
    {"key": "L5", "progress": 52, "label": "L5 公司映射"},
    {"key": "L6", "progress": 62, "label": "L6 求证清单"},
]


def set_progress(
    run_id: int,
    *,
    stage: str,
    message: str,
    progress: float,
    progress_label: str = "",
    status: str | None = None,
    **extra: Any,
) -> None:
    fields: dict[str, Any] = {
        "stage": stage,
        "message": message,
        "progress": progress,
        "progress_label": progress_label or message,
    }
    if status is not None:
        fields["status"] = status
    fields.update(extra)
    with get_db() as conn:
        store.search_run_update(conn, run_id, **fields)


async def pulse_thinking(run_id: int, stop: asyncio.Event) -> None:
    """深度思考进行中时，推进 L1–L6 进度条（与真实 LLM 并行）。"""
    for step in THINKING_STEPS:
        if stop.is_set():
            return
        set_progress(
            run_id,
            stage=f"thinking_{step['key']}",
            message=f"深度思考中 · {step['label']}",
            progress=float(step["progress"]),
            progress_label=step["label"],
            status="running",
        )
        try:
            await asyncio.wait_for(stop.wait(), timeout=7.5)
            return
        except asyncio.TimeoutError:
            continue


STAGE_META = {
    "boot": (2, "启动任务"),
    "web": (6, "检索公开网页摘句"),
    "thinking": (20, "深度思考分层理解"),
    "intros": (75, "撰写个股介绍（角色+营收）"),
    "awaiting_selection": (80, "等待你确认名单"),
    "merge": (82, "别名合并判断"),
    "announcements": (88, "巨潮公告收窄"),
    "filings": (94, "财报/IR 求证"),
    "done": (100, "完成"),
    "error": (100, "失败"),
}
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import PROMPTS_DIR
from .client import chat_json
from .templates import fill_template

PROMPT_PATH = PROMPTS_DIR / "alias_merge.json"


def load_prompt() -> dict[str, Any]:
    return json.loads(Path(PROMPT_PATH).read_text(encoding="utf-8"))


async def judge_alias_merge(
    *,
    new_name: str,
    new_definition: str,
    new_aliases: list[str],
    new_stocks: list[dict[str, str]],
    existing_concepts: list[dict[str, Any]],
) -> dict[str, Any]:
    prompt = load_prompt()
    if not existing_concepts:
        return {
            "decision": "new",
            "target_canonical_name": new_name,
            "target_concept_id": None,
            "reason": "库内尚无概念，作为新概念入库",
            "confidence": 1.0,
        }

    # 禁止 str.format：提示词里的 JSON 示例含 { "decision": ... } 会炸
    user = fill_template(
        prompt["user_template"],
        new_name=new_name,
        new_definition=new_definition or "",
        new_aliases="、".join(new_aliases) or "无",
        new_stocks=json.dumps(new_stocks[:12], ensure_ascii=False),
        existing_concepts_json=json.dumps(existing_concepts[:40], ensure_ascii=False),
    )
    try:
        result = await chat_json(prompt["system"], user)
    except Exception as exc:  # noqa: BLE001
        return {
            "decision": "pending",
            "target_canonical_name": new_name,
            "target_concept_id": None,
            "reason": f"别名合并调用失败，改待确认：{exc}",
            "confidence": 0.0,
        }
    if not isinstance(result, dict):
        return {
            "decision": "pending",
            "target_canonical_name": new_name,
            "target_concept_id": None,
            "reason": "别名合并模型返回格式异常，改待确认",
            "confidence": 0.0,
        }
    decision = str(result.get("decision", "pending")).lower()
    if decision not in {"merge", "pending", "new"}:
        decision = "pending"
    confidence = float(result.get("confidence") or 0)
    auto_min = float(prompt.get("auto_merge_min_confidence", 0.85))
    # 高把握才自动合并；否则降为 pending
    if decision == "merge" and confidence < auto_min:
        decision = "pending"
        result["reason"] = (result.get("reason") or "") + f"（把握 {confidence:.2f} < {auto_min}，改待确认）"
    result["decision"] = decision
    result["confidence"] = confidence
    result["auto_merge_min_confidence"] = auto_min
    return result
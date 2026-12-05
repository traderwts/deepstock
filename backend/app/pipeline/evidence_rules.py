from __future__ import annotations

from typing import Any

from ..config import RELATIONS_RANK

FORMAL_RELATIONS = {"仅公告布局", "订单或在建", "收入已兑现"}


def evidence_is_usable(ev: dict[str, Any] | None) -> bool:
    """正式关系所需：有摘句，且不是「仅标题」占位；优先要求正文/链接。"""
    if not isinstance(ev, dict) or ev.get("error"):
        return False
    if ev.get("kind") == "inquiry" or ev.get("supports") is False:
        return False
    excerpt = (ev.get("excerpt") or "").strip()
    if not excerpt or excerpt.startswith("[仅标题]"):
        return False
    if ev.get("skipped_no_text"):
        return False
    # 有正文标 has_body，或至少有可点开的链接 + 非空摘句
    if ev.get("has_body"):
        return True
    url = (ev.get("url") or "").strip()
    return bool(url) and len(excerpt) >= 20


def usable_evidence_for_code(
    evidence: list[dict[str, Any]],
    code: str,
    *,
    kinds: set[str] | None = None,
) -> list[dict[str, Any]]:
    code = (code or "").zfill(6) if code and str(code).isdigit() else (code or "")
    out: list[dict[str, Any]] = []
    for ev in evidence:
        if not evidence_is_usable(ev):
            continue
        if kinds and (ev.get("kind") or "") not in kinds:
            continue
        ev_code = str(ev.get("code") or "").zfill(6) if str(ev.get("code") or "").isdigit() else ""
        if code and ev_code and ev_code != code:
            continue
        out.append(ev)
    return out


def clamp_relation(
    relation: str,
    *,
    has_announcement_body: bool,
    has_filing_body: bool,
    has_inquiry: bool,
) -> tuple[str, str]:
    """无可用正文证据不得抬正式档；问询函降温；收入档必须有财报正文。"""
    note = ""
    if relation not in RELATIONS_RANK:
        relation = "纯市场传说"

    if relation in FORMAL_RELATIONS and not (has_announcement_body or has_filing_body):
        relation = "纯市场传说"
        note = "无可用正文摘句/链接，不进正式关系"

    if relation == "收入已兑现" and not has_filing_body:
        relation = "仅公告布局" if has_announcement_body else "纯市场传说"
        note = (note + "；" if note else "") + "无年报/财报正文，禁止抬到收入已兑现"

    if relation == "订单或在建" and not (has_filing_body or has_announcement_body):
        relation = "纯市场传说"
        note = (note + "；" if note else "") + "订单/在建档缺少正文证据"

    if has_inquiry and RELATIONS_RANK.get(relation, 0) > RELATIONS_RANK["仅公告布局"]:
        relation = "仅公告布局" if has_announcement_body else "纯市场传说"
        note = (note + "；" if note else "") + "问询/关注函降温，不作看多证据"

    return relation, note


def should_persist_evidence(ev: dict[str, Any]) -> bool:
    """入库证据：至少要有标题或摘句；正式 fact 还需可用摘句。"""
    if not isinstance(ev, dict) or ev.get("error"):
        return False
    title = (ev.get("title") or "").strip()
    excerpt = (ev.get("excerpt") or "").strip()
    if not title and not excerpt:
        return False
    if ev.get("hypothesis_or_fact") == "fact" and not evidence_is_usable(ev):
        # 降级为假说材料仍可留档（标题线索），但标记 hypothesis
        ev["hypothesis_or_fact"] = "hypothesis"
    return True

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from ..config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL


class LLMError(RuntimeError):
    pass


def _soft_repair_json(text: str) -> str:
    """常见 LLM JSON 瑕疵：尾逗号、全角标点。"""
    fixed = text.replace("，", ",").replace("：", ":")
    fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
    return fixed


def _extract_json(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    candidates = [text]
    m = re.search(r"\{[\s\S]*\}|\[[\s\S]*\]", text)
    if m:
        candidates.append(m.group(0))
    last_err: Exception | None = None
    for raw in candidates:
        for attempt in (raw, _soft_repair_json(raw)):
            try:
                return json.loads(attempt)
            except json.JSONDecodeError as exc:
                last_err = exc
                continue
    raise LLMError(f"模型 JSON 解析失败: {last_err}; 片段: {text[:400]}")


async def chat_text(
    system: str,
    user: str,
    *,
    temperature: float = 0.2,
    thinking: bool = False,
    timeout: float = 120.0,
) -> str:
    if not DEEPSEEK_API_KEY:
        raise LLMError("缺少 DEEPSEEK_API_KEY，请写入本地 .env")
    payload: dict[str, Any] = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    # 分层透彻分析开启 thinking；thinking 模式下 temperature 不生效
    if thinking:
        payload["thinking"] = {"type": "enabled"}
    else:
        payload["temperature"] = temperature
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(
            f"{DEEPSEEK_BASE_URL}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        if r.status_code >= 400:
            raise LLMError(f"DeepSeek API {r.status_code}: {r.text[:500]}")
        data = r.json()
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        if not isinstance(msg, dict):
            raise LLMError(f"DeepSeek message 非对象: {type(msg).__name__}")
        content = msg.get("content")
        if content is None:
            # thinking 模式偶发只回 reasoning；当作失败触发上层降级/重试
            content = msg.get("reasoning_content") or ""
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        return content


async def chat_json(
    system: str,
    user: str,
    *,
    temperature: float = 0.1,
    thinking: bool = False,
    timeout: float = 120.0,
) -> Any:
    text = await chat_text(
        system, user, temperature=temperature, thinking=thinking, timeout=timeout
    )
    try:
        parsed = _extract_json(text)
    except LLMError:
        # thinking 模式偶发吐出破损超大 JSON；降级再要一次结构化结果
        if not thinking:
            raise
        text = await chat_text(
            system,
            user + "\n\n请只输出合法 JSON 对象，不要 markdown，不要注释。",
            temperature=temperature,
            thinking=False,
            timeout=timeout,
        )
        parsed = _extract_json(text)
    # 偶尔抽到 JSON 字符串本身；再解一层
    if isinstance(parsed, str):
        try:
            parsed = json.loads(parsed)
        except json.JSONDecodeError:
            raise LLMError(f"模型返回了字符串而非 JSON 对象: {parsed[:200]}")
    return parsed
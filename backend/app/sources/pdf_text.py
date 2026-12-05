from __future__ import annotations

import io
import re
from typing import Any


def extract_pdf_text(
    raw: bytes,
    *,
    max_chars: int = 6000,
    max_pages: int = 40,
    focus_page_limit: int = 6,
) -> dict[str, Any]:
    """从 PDF 字节提取文本层。无文本层则 skipped_no_text=True，不做 OCR。"""
    try:
        from pypdf import PdfReader
    except ImportError:
        return {
            "text": None,
            "skipped_no_text": True,
            "reason": "未安装 pypdf",
            "chars": 0,
        }

    try:
        reader = PdfReader(io.BytesIO(raw))
        # 年报很长：扫前 N 页，优先保留含收入结构关键词的页
        page_texts: list[str] = []
        for page in reader.pages[: max(1, max_pages)]:
            try:
                t = page.extract_text() or ""
            except Exception:  # noqa: BLE001
                t = ""
            t = re.sub(r"[ \t]+", " ", t)
            t = re.sub(r"\n{3,}", "\n\n", t).strip()
            if t:
                page_texts.append(t)

        if not page_texts:
            return {
                "text": None,
                "skipped_no_text": True,
                "reason": "无文本层（可能是扫描件），已跳过 OCR",
                "chars": 0,
            }

        focus_keys = (
            "管理层讨论与分析",
            "经营情况讨论与分析",
            "主营业务分析",
            "营业收入",
            "主营业务",
            "分部",
            "分行业",
            "分产品",
            "合同负债",
            "在建工程",
            "研发投入",
            "昇腾",
            "算力",
            "服务器",
            "人工智能",
        )
        focus_pages = [t for t in page_texts if any(k in t for k in focus_keys)]
        head = page_texts[:4]
        chosen = list(dict.fromkeys(head + focus_pages[: max(1, focus_page_limit)]))
        if len("\n\n".join(chosen)) < min(2000, max_chars // 2):
            chosen = page_texts[: max(8, focus_page_limit + 2)]
        text = "\n\n".join(chosen).strip()
        zh_len = len(re.findall(r"[\u4e00-\u9fff]", text))
        if zh_len < 40 and len(text) < 80:
            return {
                "text": None,
                "skipped_no_text": True,
                "reason": "文本层过少，视为不可用（不做 OCR）",
                "chars": len(text),
            }
        clipped = text[:max_chars]
        return {
            "text": clipped,
            "skipped_no_text": False,
            "reason": "",
            "chars": len(clipped),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "text": None,
            "skipped_no_text": True,
            "reason": f"PDF 解析失败: {exc}",
            "chars": 0,
        }


def _score_windows(text: str, keys: list[str], *, max_len: int) -> str:
    best = ""
    best_score = -1
    chunks = re.split(r"(?<=[。！？\n])", text)
    window: list[str] = []
    buf = ""
    for c in chunks:
        if len(buf) + len(c) < 280:
            buf += c
            continue
        window.append(buf)
        buf = c
    if buf:
        window.append(buf)
    if not window:
        window = [text[:max_len]]
    for w in window:
        score = sum(1 for k in keys if k in w) if keys else 0
        if score > best_score:
            best_score = score
            best = w.strip()
    if not best:
        best = text[:max_len]
    return best[:max_len]


def pick_excerpt(text: str, keywords: list[str], *, max_len: int = 480) -> str:
    """从正文里挑一段更相关的摘句；优先管理层讨论段内命中。"""
    if not text:
        return ""
    keys = [k for k in keywords if k and len(k) >= 2]
    for anchor in ("管理层讨论与分析", "经营情况讨论与分析", "主营业务分析"):
        idx = text.find(anchor)
        if idx >= 0:
            mda = text[idx : idx + 12000]
            hit = _score_windows(mda, keys, max_len=max_len)
            if keys and any(k in hit for k in keys):
                return hit
            if not keys:
                return mda[:max_len]
            # 概念词未命中时仍返回 MD&A 开头，优于随机财务表
            return mda[:max_len]
    return _score_windows(text, keys, max_len=max_len)
"""假股票名过滤：网页/模型常把半截句子当成公司名。"""

from __future__ import annotations

import re

# 明显不是公司简称的片段 / 虚词
_JUNK_SUBSTR = (
    "公开信息",
    "上市公司",
    "信息披露",
    "根据",
    "相关股票",
    "概念股",
    "产业链",
    "东方财富",
    "同花顺",
    "巨潮资讯",
    "年报",
    "中报",
    "公告显示",
    "资料来源",
    "如下",
    "本公司",
    "本报告",
    "不适用",
    "相关的",
    "相关",
    "布局",
    "涉及",
    "包括",
    "以及",
    "或者",
    "部分",
    "一些",
    "这类",
    "关注",
    "看好",
    "受益",
    "标的",
    "等软",
    "等方",
    "方向",
    "领域",
    "赛道",
    "板块",
    "主题",
    "概念",
)

_JUNK_EXACT = {
    "公开信息",
    "上市公司",
    "股上市公司公开信息",
    "公司公开信息",
    "相关公司",
    "有关公司",
    "龙头公司",
    "标的公司",
    "目标公司",
    "上述公司",
    "该公司",
    "本公司",
    "工业软件",
    "应用软件",
    "基础软件",
    "数据库",
}

# 句子碎片起手字（「一些」被截成「些」）
_BAD_PREFIX = (
    "些",
    "的",
    "和",
    "与",
    "及",
    "等",
    "其",
    "该",
    "本",
    "各",
    "多",
    "若",
    "如",
    "对",
    "在",
    "从",
    "向",
    "把",
    "被",
    "将",
    "已",
    "未",
    "无",
    "有",
    "是",
    "为",
    "以",
    "并",
    "还",
    "也",
    "又",
    "则",
    "而",
)

# 公司名粗提后缀：过宽后缀（软件/信息）只允许「短词根+后缀」
COMPANY_SUFFIXES = (
    "股份",
    "科技",
    "集团",
    "电子",
    "材料",
    "生物",
    "能源",
    "智能",
    "软件",
    "光电",
    "微电子",
    "网络",
    "通信",
    "制药",
    "医药",
)

_LOOSE_SUFFIXES = {"软件", "信息", "智能", "网络", "通信"}


def is_plausible_stock_name(name: str, code: str = "") -> bool:
    """能否当成分股。无 6 位代码时极严；有代码也不接受句子碎片。"""
    name = (name or "").strip()
    code = re.sub(r"\D", "", str(code or ""))
    if len(code) == 6 and not name:
        return True
    if not name:
        return False
    if name in _JUNK_EXACT:
        return False
    if any(j in name for j in _JUNK_SUBSTR):
        return False
    # 半截句子 / 过长描述
    if len(name) > 8:
        return False
    if re.search(r"[，。；：、（）()《》\[\]\dA-Za-z的与和及]", name):
        return False
    if name.startswith(_BAD_PREFIX):
        return False
    # 「布局工业软件」「工业软件」这类方向词，不是票
    if name.endswith(("软件", "系统", "平台", "服务", "业务", "产品")):
        stem = name
        for suf in ("软件", "系统", "平台", "服务", "业务", "产品", *_LOOSE_SUFFIXES):
            if name.endswith(suf):
                stem = name[: -len(suf)]
                break
        if len(stem) > 4 or len(stem) < 2:
            return False
        # 词根里带行业方向词 → 假名；白名单才放行「中国软件」等
        _ok_stems = {"中国", "用友", "金山", "东软", "中科", "启明", "宝信", "华宇", "太极", "诚迈", "润和"}
        if any(x in stem for x in ("布局", "工业", "应用", "基础", "相关", "向量", "关的", "局工")):
            if stem not in _ok_stems:
                return False
        if stem in {"工业", "应用", "基础", "布局", "相关", "数据", "向量", "数据库"}:
            return False
        if stem not in _ok_stems and any(x in stem for x in ("工业", "应用", "基础")):
            return False
    # 无代码：必须像 A 股简称（通常 3–4 字，或带明确公司后缀）
    if len(code) != 6:
        if len(name) < 3:
            return False
        has_suf = any(name.endswith(s) for s in COMPANY_SUFFIXES)
        if not has_suf and len(name) > 4:
            return False
    return True


def filter_stock_dicts(items: list[dict], *, require_code: bool = False) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for s in items or []:
        if not isinstance(s, dict):
            continue
        name = (s.get("name") or "").strip()
        code = re.sub(r"\D", "", str(s.get("code") or ""))
        if require_code and len(code) != 6:
            continue
        if not is_plausible_stock_name(name, code):
            continue
        key = code if len(code) == 6 else name
        if not key or key in seen:
            continue
        seen.add(key)
        item = dict(s)
        if len(code) == 6:
            item["code"] = code
        item["name"] = name or item.get("name") or ""
        out.append(item)
    return out

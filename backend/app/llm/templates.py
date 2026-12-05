from __future__ import annotations


def fill_template(template: str, **kwargs: object) -> str:
    """用 {{name}} 或 {name} 替换；不会把 JSON 花括号当 format 字段。"""
    out = template
    for key, value in kwargs.items():
        text = "" if value is None else str(value)
        out = out.replace("{{" + key + "}}", text)
        out = out.replace("{" + key + "}", text)
    return out
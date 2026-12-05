#!/usr/bin/env python3
"""把 harness-plugin/cordis.yml 里的路径写成当前机器的绝对路径。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
plugin = (ROOT / "harness-plugin" / "src" / "index.ts").resolve()
yml = ROOT / "harness-plugin" / "cordis.yml"
content = f"""# 自动生成：python scripts/patch_cordis_path.py
- insert:
    - id: concept-searcher-tools
      name: "{plugin.as_posix()}"
"""
yml.write_text(content, encoding="utf-8")
print(f"wrote {yml}\n  -> {plugin}")
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8787"))

_db = os.getenv("DATABASE_PATH", "./backend/data/concepts.db")
DATABASE_PATH = Path(_db)
if not DATABASE_PATH.is_absolute():
    DATABASE_PATH = (ROOT / DATABASE_PATH).resolve()

LOCAL_FILINGS_DIR = os.getenv("LOCAL_FILINGS_DIR", "").strip()
# Grokbot 等清洗后的「管理层讨论与分析」txt 目录；优先于原始年报全文
_mda = os.getenv("MDA_CLEAN_DIR", "./backend/data/mda_clean")
MDA_CLEAN_DIR = Path(_mda)
if not MDA_CLEAN_DIR.is_absolute():
    MDA_CLEAN_DIR = (ROOT / MDA_CLEAN_DIR).resolve()
MDA_CLEAN_DIR.mkdir(parents=True, exist_ok=True)

HARNESS_ENABLED = os.getenv("HARNESS_ENABLED", "0").strip() in {"1", "true", "True"}
DSH_HOME = os.getenv("DSH_HOME", "").strip()

PROMPTS_DIR = ROOT / "prompts"
DESIGN_PATH = ROOT / "config" / "design.json"
CACHE_DIR = ROOT / "backend" / "data" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

RELATIONS_RANK = {
    "纯市场传说": 1,
    "仅公告布局": 2,
    "订单或在建": 3,
    "收入已兑现": 4,
}

ANNOUNCEMENT_KEYWORDS = [
    "并购",
    "重组",
    "对外投资",
    "设立子公司",
    "战略合作",
    "重大合同",
    "中标",
    "定增",
    "可转债",
    "募资",
    "经营范围",
    "停牌",
    "复牌",
    "问询函",
    "关注函",
]

INQUIRY_KEYWORDS = ["问询函", "关注函", "监管函"]
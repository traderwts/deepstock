# DeepStock

A 股概念股研究助手（本地 Web）：对话搜索 → 公告/年报求证 → 概念广场入库。  
**v0.1** 本地可用原型。不是交易/择时/估值系统，不做买卖建议。

## 功能概览

- **对话搜索**：输入主题，分层理解产业链，给出分点结论 + 鱼骨图
- **概念广场**：搜索结果入库；可删除概念；划词弹出搜索
- **求证链**：巨潮公告收窄 → 本地年报/MD&A / 业绩摘要
- **关系四档**：收入已兑现 > 订单或在建 > 仅公告布局 > 纯市场传说

## 环境要求

- Python 3.11+
- Node.js 18+
- DeepSeek API Key

## 快速启动

### 1. 环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY
```

密钥只放在 `.env`，**不要提交仓库**。

### 2. 后端

```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
pip install -r backend/requirements.txt

$env:PYTHONPATH="backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8788
```

健康检查：http://127.0.0.1:8788/api/health

### 3. 前端

```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

打开：http://127.0.0.1:5173/

> 前端默认把 `/api` 代理到 `8788`（见 `frontend/vite.config.ts`）。

## 使用提示

1. 在对话页输入概念（如「向量数据库」「机器人大脑」）
2. 等待进度条跑完（名单长时公告/财报可能需十几分钟）
3. 结果进概念广场；点鱼骨看个股要点（需有 6 位代码）
4. 划选任意文字可点弹出的「搜索」

## 仓库里有什么 / 没有什么

| 包含 | 不包含（本地生成） |
|------|-------------------|
| 前后端源码、`prompts/`、`config/` | `.env`、SQLite 库 |
| Harness 插件骨架 | `backend/data/annual_text/` 年报缓存 |
| `.env.example` | PDF、巨潮缓存 |

首次跑通后，可用脚本按需同步年报文本（慢节奏防限流）：

```bash
$env:PYTHONPATH="backend"
python scripts/sync_annual_reports.py --codes 600519,000001 --batch-size 5 --delay 6
```

## 可选：DeepSeek Harness

```bash
python scripts/patch_cordis_path.py
npx @deepseek-ai/dsh web --patch ./harness-plugin/cordis.yml --no-open
```

## License

Private / 自用原型。发布到 GitHub 前请自行补充许可证与账号信息。

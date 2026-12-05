/**
 * DeepSeek Harness 插件：任意概念的通用研究工具（不写死某一热点）。
 * 不重写 agent 循环；通过 skill + tools 套壳本地 FastAPI 流水线。
 */
import type { Context } from "@deepseek-ai/cordis"
import { defineTool } from "@deepseek-ai/dsh-tools"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

export const name = "concept-searcher-tools"
export const inject = ["tools", "skills"]

const API = process.env.CONCEPT_API_BASE || "http://127.0.0.1:8787/api"

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`API ${res.status}: ${text.slice(0, 400)}`)
  }
  return res.json() as Promise<T>
}

export function apply(ctx: Context) {
  try {
    const here = dirname(fileURLToPath(import.meta.url))
    const skillPath = join(here, "../../skills/concept-three-step-search/SKILL.md")
    const body = readFileSync(skillPath, "utf8")
    const instructions = body.replace(/^---[\s\S]*?---\s*/, "")
    ctx.skills.register({
      name: "concept-three-step-search",
      description:
        "任意A股概念通用研究：先理解产业链与相关主题簇，再假说→公告→财报；个股含链上角色与营收占比。",
      instructions,
    })
  } catch (err) {
    console.warn("[concept-searcher] skill register skipped:", err)
  }

  ctx.tools.register(
    defineTool({
      name: "concept_search_start",
      description:
        "对任意概念启动研究：先 LLM 理解产业链/相关主题，再产出假说名单与个股介绍草稿。适用于昇腾、国产算力、固态电池等任何主题。",
      parameters: {
        query: {
          type: "string",
          required: true,
          description: "任意概念、别名、代码或简称",
        },
        include_jiuyan: {
          type: "boolean",
          description: "是否顺带检索韭研公社",
        },
      },
      output: {
        schema: { type: "object", additionalProperties: true },
        render: (_args, value) => [
          { type: "text", text: JSON.stringify(value, null, 2) },
        ],
      },
      async execute(args) {
        return api("/search", {
          method: "POST",
          body: JSON.stringify({
            query: args.query,
            pause_after_hypothesis: true,
            include_jiuyan: Boolean(args.include_jiuyan),
          }),
        })
      },
    })
  )

  ctx.tools.register(
    defineTool({
      name: "concept_search_continue",
      description:
        "用户勾选后：巨潮公告收窄 + 财报/IR 求证，返回材料 digest、链上角色与营收占比介绍，并入库。",
      parameters: {
        run_id: { type: "number", required: true },
        selected_stocks: {
          type: "array",
          required: true,
          items: {
            type: "object",
            properties: {
              code: { type: "string" },
              name: { type: "string" },
            },
          },
        },
      },
      output: {
        schema: { type: "object", additionalProperties: true },
        render: (_args, value) => [
          { type: "text", text: JSON.stringify(value, null, 2) },
        ],
      },
      async execute(args) {
        return api("/search/continue", {
          method: "POST",
          body: JSON.stringify({
            run_id: args.run_id,
            selected_stocks: args.selected_stocks,
          }),
        })
      },
    })
  )

  ctx.tools.register(
    defineTool({
      name: "concept_daily_update",
      description: "今日更新：韭研热点 → 同一套通用三步流水线。",
      parameters: {},
      output: {
        schema: { type: "object", additionalProperties: true },
        render: (_args, value) => [
          { type: "text", text: JSON.stringify(value, null, 2) },
        ],
      },
      async execute() {
        return api("/daily/run", { method: "POST", body: "{}" })
      },
    })
  )

  ctx.tools.register(
    defineTool({
      name: "concept_list_pending_merges",
      description: "列出待确认的概念别名合并（相关主题簇拿不准时）。",
      parameters: {},
      output: {
        schema: { type: "object", additionalProperties: true },
        render: (_args, value) => [
          { type: "text", text: JSON.stringify(value, null, 2) },
        ],
      },
      async execute() {
        return api("/merges/pending")
      },
    })
  )

  console.log("[concept-searcher-tools] loaded; API=", API)
}
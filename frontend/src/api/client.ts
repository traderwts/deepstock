const BASE = "/api"

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        ...(init?.headers || {}),
      },
    })
  } catch {
    throw new Error("连不上后端（8787）。请确认 API 已启动后重试。")
  }
  if (!res.ok) {
    const text = (await res.text()).trim()
    if (res.status === 500 || res.status === 502 || res.status === 504) {
      throw new Error(
        text && !text.startsWith("<!")
          ? text.slice(0, 300)
          : `后端错误 HTTP ${res.status}（可能刚热重载或进程挂了，请再试一次）`
      )
    }
    throw new Error(text || `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

export type ConceptCard = {
  id: number
  canonical_name: string
  definition: string
  conclusion?: string
  status: string
  confidence: number
  source: string
  watched: number
  aliases: string[]
  stock_count: number
  latest_evidence_at?: string | null
  created_at: string
  updated_at: string
}

export const api = {
  listConcepts: (tab: string, q?: string) =>
    req<{ items: ConceptCard[] }>(
      `/concepts?tab=${encodeURIComponent(tab)}${q ? `&q=${encodeURIComponent(q)}` : ""}`
    ),
  getConcept: (id: number) => req<any>(`/concepts/${id}`),
  watch: (id: number, watched: boolean) =>
    req(`/concepts/${id}/watch`, { method: "POST", body: JSON.stringify({ watched }) }),
  splitAlias: (id: number, alias: string) =>
    req(`/concepts/${id}/split-alias`, {
      method: "POST",
      body: JSON.stringify({ alias }),
    }),
  undoMerge: (id: number) => req(`/concepts/${id}/undo-merge`, { method: "POST", body: "{}" }),
  saveConclusion: (id: number, conclusion: string) =>
    req(`/concepts/${id}/conclusion`, {
      method: "POST",
      body: JSON.stringify({ conclusion }),
    }),
  deleteConcept: (id: number) =>
    req<{ ok: boolean }>(`/concepts/${id}`, { method: "DELETE" }),
  searchStart: (query: string, pause = false) =>
    req<any>("/search", {
      method: "POST",
      body: JSON.stringify({
        query,
        pause_after_hypothesis: pause,
        async_mode: true,
      }),
    }),
  askScoped: (body: {
    scope: "chain" | "stock"
    question: string
    concept_id?: number
    code?: string
    name?: string
  }) =>
    req<{ answer: string; scope: string; code?: string; name?: string }>("/ask/scoped", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  searchContinue: (run_id: number, selected_stocks: { code: string; name: string }[]) =>
    req<any>("/search/continue", {
      method: "POST",
      body: JSON.stringify({ run_id, selected_stocks, async_mode: true }),
    }),
  getRun: (id: number) => req<any>(`/search/runs/${id}`),
  globalSearch: (q: string) => req<any>(`/search/global?q=${encodeURIComponent(q)}`),
  getStock: (code: string) => req<any>(`/stocks/${code}`),
  pendingMerges: () => req<{ items: any[] }>("/merges/pending"),
  decideMerge: (id: number, accept: boolean) =>
    req(`/merges/pending/${id}`, {
      method: "POST",
      body: JSON.stringify({ accept }),
    }),
  dailyRun: () => req<any>("/daily/run", { method: "POST", body: "{}" }),
  dailyLatest: () => req<{ item: any }>("/daily/latest"),
  ask: (question: string, concept_id?: number) =>
    req<{
      answer: string
      mode: string
      free_weight: number
      strict_weight: number
      need_hypothesis_gate: boolean
      action: "answer_only" | "start_concept_search"
      search_query: string
      free_draft?: string
      strict_draft?: any
      route?: any
      shell_stats?: any
    }>("/ask", {
      method: "POST",
      body: JSON.stringify({ question, concept_id }),
    }),
  askFinalize: (body: {
    question: string
    mode: string
    free_weight: number
    strict_weight: number
    free_draft: string
    phase: "hypothesis" | "materials"
    payload: any
  }) =>
    req<{ answer: string }>("/ask/finalize", {
      method: "POST",
      body: JSON.stringify(body),
    }),
}
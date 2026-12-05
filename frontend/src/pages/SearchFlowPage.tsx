import { useMemo, useState } from "react"
import { useLocation, useNavigate } from "react-router-dom"
import { api } from "../api/client"

type Stock = { code?: string; name?: string; from?: string; note?: string; label?: string }

export default function SearchFlowPage() {
  const loc = useLocation()
  const navigate = useNavigate()
  const initial = (loc.state || {}) as any
  const hypo = initial.hypothesis || {}
  const runId = initial.run_id as number | undefined

  const rumored: Stock[] = hypo.rumored_stocks || []
  const [selected, setSelected] = useState<Record<string, boolean>>(() => {
    const m: Record<string, boolean> = {}
    rumored.forEach((s, i) => {
      m[`${s.code || ""}|${s.name || ""}|${i}`] = true
    })
    return m
  })
  const [stage, setStage] = useState<"hypothesis" | "announcements" | "filings" | "done">(
    "hypothesis"
  )
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [mergeInfo, setMergeInfo] = useState<string | null>(null)

  const keys = useMemo(
    () => rumored.map((s, i) => `${s.code || ""}|${s.name || ""}|${i}`),
    [rumored]
  )

  if (!runId) {
    return (
      <div className="card empty">
        没有进行中的搜索。请从顶栏发起「搜索并入库」。
      </div>
    )
  }

  async function continuePipeline() {
    setBusy(true)
    setErr(null)
    setStage("announcements")
    try {
      const stocks = rumored
        .map((s, i) => ({ s, k: keys[i] }))
        .filter(({ k }) => selected[k])
        .map(({ s }) => ({ code: s.code || "", name: s.name || "" }))
      if (!stocks.length) {
        setErr("请至少勾选一只候选股票。不要对全市场读财报。")
        setBusy(false)
        setStage("hypothesis")
        return
      }
      // 短暂展示阶段，再真正请求
      setTimeout(() => setStage("filings"), 600)
      const result = await api.searchContinue(runId!, stocks)
      setStage("done")
      const action = result.merge?.action
      const judgment = result.merge?.judgment
      if (action === "merged") {
        setMergeInfo(
          `已自动合并到主概念（把握 ${((judgment?.confidence || 0) * 100).toFixed(0)}%）：${judgment?.reason || ""}`
        )
      } else if (action === "pending") {
        setMergeInfo(`别名合并拿不准，已写入待确认：${judgment?.reason || ""}`)
      }
      if (result.concept_id) {
        setTimeout(() => navigate(`/concepts/${result.concept_id}`), 800)
      }
    } catch (e: any) {
      setErr(e.message || String(e))
      setStage("hypothesis")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <h1 className="page-title">手搜流水线</h1>
      <div className="stage-bar">
        <div className={`stage ${stage === "hypothesis" ? "on" : "done"}`}>1 假说层</div>
        <div
          className={`stage ${
            stage === "announcements" ? "on" : stage === "filings" || stage === "done" ? "done" : ""
          }`}
        >
          2 公告收窄
        </div>
        <div className={`stage ${stage === "filings" ? "on" : stage === "done" ? "done" : ""}`}>
          3 财报求证
        </div>
      </div>

      {err && <div className="banner danger">{err}</div>}
      {mergeInfo && <div className="banner">{mergeInfo}</div>}
      {(hypo.materials_errors || []).length > 0 && (
        <div className="banner warn">
          部分舆情源失败（已直说，未编造）：
          {(hypo.materials_errors || []).map((e: any) => e.excerpt || e.title).join("；")}
        </div>
      )}

      <div className="card" style={{ marginBottom: 22 }}>
        <h2 style={{ fontSize: 28, marginTop: 0 }}>{hypo.canonical_name || "概念草稿"}</h2>
        <span className="badge hypothesis">舆情假说</span>
        <p style={{ fontSize: 19 }}>{hypo.definition}</p>
        <div className="meta-row">
          {(hypo.aliases || []).map((a: string) => (
            <span className="badge" key={a}>
              {a}
            </span>
          ))}
        </div>
      </div>

      <div className="card" style={{ marginBottom: 22 }}>
        <h2 style={{ fontSize: 26, marginTop: 0 }}>假说名单</h2>
        <p className="muted">勾掉明显不相关的，再进入公告/财报步骤。</p>
        <table className="table">
          <thead>
            <tr>
              <th>选</th>
              <th>代码</th>
              <th>简称</th>
              <th>来源</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            {rumored.map((s, i) => {
              const k = keys[i]
              const from = s.from === "xiaozuowen" ? "小作文" : "网页"
              return (
                <tr key={k}>
                  <td>
                    <input
                      type="checkbox"
                      checked={!!selected[k]}
                      onChange={(e) =>
                        setSelected((prev) => ({ ...prev, [k]: e.target.checked }))
                      }
                      style={{ width: 22, height: 22 }}
                    />
                  </td>
                  <td>{s.code || "—"}</td>
                  <td>{s.name}</td>
                  <td>
                    <span className="badge hypothesis">来自{from}</span>
                  </td>
                  <td className="muted">{s.note || s.label || ""}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {!rumored.length && (
          <div className="banner warn">假说层没有抽出成分股。可返回修改查询词，或仍继续（将几乎无候选）。</div>
        )}
        <button
          className="btn btn-primary"
          type="button"
          style={{ marginTop: 18 }}
          disabled={busy}
          onClick={continuePipeline}
        >
          {busy ? "正在公告收窄 / 财报求证…" : "确认名单，继续求证并入库"}
        </button>
      </div>
    </div>
  )
}
import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { api } from "../api/client"

export default function MergesPage() {
  const [items, setItems] = useState<any[]>([])
  const [err, setErr] = useState<string | null>(null)

  async function load() {
    try {
      const r = await api.pendingMerges()
      setItems(r.items)
    } catch (e: any) {
      setErr(e.message || String(e))
    }
  }

  useEffect(() => {
    load()
  }, [])

  return (
    <div>
      <h1 className="page-title">待确认合并</h1>
      <p className="muted">LLM 拿不准的别名合并停在这里。不会偷偷并。</p>
      {err && <div className="banner danger">{err}</div>}
      {!items.length ? (
        <div className="card empty">当前没有待确认项。</div>
      ) : (
        <div className="grid">
          {items.map((m) => (
            <div className="card" key={m.id}>
              <h2 style={{ fontSize: 24, marginTop: 0 }}>
                <Link to={`/concepts/${m.a_id}`}>{m.a_name}</Link>
                <span className="muted"> ↔ </span>
                <Link to={`/concepts/${m.b_id}`}>{m.b_name}</Link>
              </h2>
              <p style={{ fontSize: 18 }}>{m.llm_reason || "无理由"}</p>
              <div className="meta-row">
                <span className="badge hypothesis">把握 {(Number(m.confidence) * 100).toFixed(0)}%</span>
              </div>
              <div style={{ display: "flex", gap: 12, marginTop: 18 }}>
                <button
                  className="btn btn-primary"
                  style={{ minHeight: 48 }}
                  type="button"
                  onClick={async () => {
                    await api.decideMerge(m.id, true)
                    load()
                  }}
                >
                  合并
                </button>
                <button
                  className="btn"
                  style={{ minHeight: 48 }}
                  type="button"
                  onClick={async () => {
                    await api.decideMerge(m.id, false)
                    load()
                  }}
                >
                  保持拆分
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
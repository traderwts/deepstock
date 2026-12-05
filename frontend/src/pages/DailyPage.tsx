import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { api } from "../api/client"

export default function DailyPage() {
  const [item, setItem] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    api
      .dailyLatest()
      .then((r) => setItem(r.item))
      .catch((e) => setErr(e.message || String(e)))
  }, [])

  const summary = item?.summary || {}

  return (
    <div>
      <h1 className="page-title">今日摘要</h1>
      <p className="muted">第一版源：韭研公社。点进去仍是同一张概念页。</p>
      {err && <div className="banner danger">{err}</div>}
      {!item ? (
        <div className="card empty">还没有日报。点顶栏「今日更新」跑一次。</div>
      ) : (
        <>
          <div className="banner">
            状态 {item.status} · 源 {summary.source || item.source} ·{" "}
            {String(item.updated_at || "").slice(0, 19)}
          </div>
          {(summary.errors || []).length > 0 && (
            <div className="banner warn">
              抓取/流水线提示：{(summary.errors || []).join("；")}
            </div>
          )}
          <div className="grid">
            <div className="card">
              <h2 style={{ fontSize: 24, marginTop: 0 }}>新主题</h2>
              {(summary.new_themes || []).map((t: any, i: number) => (
                <div key={i} style={{ marginBottom: 12, fontSize: 18 }}>
                  {t.concept_id ? (
                    <Link to={`/concepts/${t.concept_id}`}>{t.name}</Link>
                  ) : (
                    t.name
                  )}
                  <span className="muted"> · {t.merge || ""}</span>
                </div>
              ))}
              {!summary.new_themes?.length && <div className="muted">无</div>}
            </div>
            <div className="card">
              <h2 style={{ fontSize: 24, marginTop: 0 }}>关系升级 / 新进</h2>
              {(summary.upgraded_stocks || []).map((s: any, i: number) => (
                <div key={i} style={{ marginBottom: 12, fontSize: 18 }}>
                  <Link to={`/stocks/${s.code}`}>{s.name || s.code}</Link>
                  <span className="muted"> → </span>
                  <Link to={`/concepts/${s.concept_id}`}>{s.canonical_name}</Link>
                  <span className="muted"> · {s.relation}</span>
                </div>
              ))}
              {!summary.upgraded_stocks?.length && <div className="muted">无</div>}
            </div>
            <div className="card">
              <h2 style={{ fontSize: 24, marginTop: 0 }}>问询 / 证伪</h2>
              {(summary.inquiries || []).map((q: any, i: number) => (
                <div key={i} style={{ marginBottom: 12, fontSize: 18 }}>
                  <span className="badge inquiry">{q.code}</span> {q.title}
                </div>
              ))}
              {!summary.inquiries?.length && <div className="muted">无</div>}
            </div>
            <div className="card">
              <h2 style={{ fontSize: 24, marginTop: 0 }}>待确认合并</h2>
              {(summary.pending_merges || []).map((m: any) => (
                <div key={m.id} style={{ marginBottom: 12, fontSize: 18 }}>
                  <Link to="/merges">
                    {m.a_name} ↔ {m.b_name}
                  </Link>
                </div>
              ))}
              {!summary.pending_merges?.length && <div className="muted">无</div>}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
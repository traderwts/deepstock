import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { api } from "../api/client"
import { SourceBadge } from "../components/Badges"

export default function SearchPage() {
  const [params] = useSearchParams()
  const q = params.get("q") || ""
  const [data, setData] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (!q) return
    api
      .globalSearch(q)
      .then(setData)
      .catch((e) => setErr(e.message || String(e)))
  }, [q])

  return (
    <div>
      <h1 className="page-title">全站检索</h1>
      <p className="muted">同时命中主名、别名、代码、简称、证据原文。</p>
      {err && <div className="banner danger">{err}</div>}
      {!q && <div className="card empty">请输入关键词。</div>}
      {data && (
        <div className="grid">
          <div className="card">
            <h2 style={{ fontSize: 24, marginTop: 0 }}>概念</h2>
            {(data.concepts || []).map((c: any) => (
              <div key={c.id} style={{ marginBottom: 14, fontSize: 18 }}>
                <Link to={`/concepts/${c.id}`}>{c.canonical_name}</Link>{" "}
                <SourceBadge source={c.source} />
              </div>
            ))}
            {!data.concepts?.length && <div className="muted">无</div>}
          </div>
          <div className="card">
            <h2 style={{ fontSize: 24, marginTop: 0 }}>股票</h2>
            {(data.stocks || []).map((s: any) => (
              <div key={s.code} style={{ marginBottom: 14, fontSize: 18 }}>
                <Link to={`/stocks/${s.code}`}>
                  {s.name} {s.code}
                </Link>
              </div>
            ))}
            {!data.stocks?.length && <div className="muted">无</div>}
          </div>
          <div className="card">
            <h2 style={{ fontSize: 24, marginTop: 0 }}>证据摘句</h2>
            {(data.evidence || []).map((e: any) => (
              <div key={e.id} style={{ marginBottom: 14, fontSize: 18 }}>
                <Link to={`/concepts/${e.concept_id}`}>{e.title || "证据"}</Link>
                <div className="muted">{(e.excerpt || "").slice(0, 120)}</div>
              </div>
            ))}
            {!data.evidence?.length && <div className="muted">无</div>}
          </div>
        </div>
      )}
    </div>
  )
}
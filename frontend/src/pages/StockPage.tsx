import { useEffect, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { api } from "../api/client"
import { RelationBadge } from "../components/Badges"
import { EvidenceList } from "../components/EvidenceList"

export default function StockPage() {
  const { code } = useParams()
  const [data, setData] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (!code) return
    api
      .getStock(code)
      .then(setData)
      .catch((e) => setErr(e.message || String(e)))
  }, [code])

  if (err) return <div className="banner danger">{err}</div>
  if (!data) return <div className="muted">加载中…</div>

  return (
    <div>
      <div className="card" style={{ marginBottom: 22 }}>
        <h1 className="page-title">
          {data.name}{" "}
          <span className="muted" style={{ fontSize: 24 }}>
            {data.code}
          </span>
        </h1>
        <p className="muted">这只股票现在挂在哪些概念上（带证据）。</p>
      </div>
      <div className="card" style={{ marginBottom: 22 }}>
        <h2 style={{ fontSize: 26, marginTop: 0 }}>所属概念</h2>
        <table className="table">
          <thead>
            <tr>
              <th>概念</th>
              <th>关系</th>
              <th>更新</th>
            </tr>
          </thead>
          <tbody>
            {(data.concepts || []).map((c: any) => (
              <tr key={`${c.concept_id}-${c.code}`}>
                <td>
                  <Link to={`/concepts/${c.concept_id}`}>{c.canonical_name}</Link>
                </td>
                <td>
                  <RelationBadge relation={c.relation} />
                </td>
                <td className="muted">{String(c.updated_at || "").slice(0, 10)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!data.concepts?.length && <div className="empty">尚未挂到任何概念</div>}
      </div>
      <div className="card">
        <h2 style={{ fontSize: 26, marginTop: 0 }}>证据时间线</h2>
        <EvidenceList items={data.evidence || []} />
      </div>
    </div>
  )
}
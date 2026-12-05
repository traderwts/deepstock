import { Link } from "react-router-dom"
import { RelationBadge } from "./Badges"

type Intro = {
  code?: string
  name?: string
  from?: string
  relation?: string
  headline?: string
  intro?: string
  chain_role?: string
  chain_layer?: string
  revenue_share?: string
  revenue_basis?: string
  why_on_list?: string
  evidence_points?: string[]
  risks?: string[]
  label?: string
  selected?: boolean
}

const LAYER: Record<string, string> = {
  upstream: "上游",
  mid: "中游",
  downstream: "下游",
  unknown: "位置待定",
}

export function StockIntroCard({
  item,
  selectable,
  checked,
  onToggle,
}: {
  item: Intro
  selectable?: boolean
  checked?: boolean
  onToggle?: () => void
}) {
  const label = item.label || "舆情假说"
  const isHypo = label.includes("假说") || label.includes("舆情")
  return (
    <article className={`stock-intro ${checked === false ? "dim" : ""}`}>
      <header className="stock-intro-head">
        {selectable && (
          <input
            type="checkbox"
            checked={checked !== false}
            onChange={onToggle}
            style={{ width: 22, height: 22 }}
            aria-label="保留该股票"
          />
        )}
        <div style={{ flex: 1 }}>
          <div className="stock-intro-title">
            {item.code ? (
              <Link to={`/stocks/${item.code}`}>
                {item.name || "未知名"} · {item.code}
              </Link>
            ) : (
              <span>{item.name || "未知名"}</span>
            )}
          </div>
          <div className="meta-row" style={{ marginTop: 8 }}>
            <span className={`badge ${isHypo ? "hypothesis" : "verified"}`}>{label}</span>
            {item.relation && <RelationBadge relation={item.relation} />}
            {item.chain_layer && (
              <span className="badge">{LAYER[item.chain_layer] || item.chain_layer}</span>
            )}
          </div>
        </div>
      </header>
      {item.headline && <h3 className="stock-intro-headline">{item.headline}</h3>}
      {(item.chain_role || item.revenue_share) && (
        <div className="stock-facts">
          {item.chain_role && (
            <div>
              <span className="muted">链上角色</span>
              <div style={{ fontSize: 18 }}>{item.chain_role}</div>
            </div>
          )}
          {item.revenue_share && (
            <div>
              <span className="muted">营收占比</span>
              <div style={{ fontSize: 18 }}>{item.revenue_share}</div>
              {item.revenue_basis && (
                <div className="muted" style={{ fontSize: 16, marginTop: 4 }}>
                  依据：{item.revenue_basis}
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <p className="stock-intro-body">{item.intro}</p>
      {item.why_on_list && (
        <p className="muted" style={{ marginTop: 10 }}>
          为何在名单上：{item.why_on_list}
        </p>
      )}
      {!!item.evidence_points?.length && (
        <ul className="stock-intro-list">
          {item.evidence_points.map((p, i) => (
            <li key={i}>{p}</li>
          ))}
        </ul>
      )}
      {!!item.risks?.length && (
        <div className="meta-row" style={{ marginTop: 10 }}>
          {item.risks.map((r, i) => (
            <span className="badge inquiry" key={i}>
              {r}
            </span>
          ))}
        </div>
      )}
    </article>
  )
}
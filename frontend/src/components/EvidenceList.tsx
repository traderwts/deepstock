import { FactBadge } from "./Badges"

export function EvidenceList({ items }: { items: any[] }) {
  if (!items?.length) {
    return <div className="muted">暂无证据。没有证据的关系不会写入正式结论。</div>
  }
  return (
    <div>
      {items.map((ev) => (
        <div className="evidence" key={ev.id || `${ev.title}-${ev.url}`}>
          <div className="title">
            {ev.url ? (
              <a href={ev.url} target="_blank" rel="noreferrer">
                {ev.title || "无标题"}
              </a>
            ) : (
              ev.title || "无标题"
            )}
          </div>
          <div className="meta-row">
            <FactBadge kind={ev.kind} />
            <span className="badge">{ev.source || "未知来源"}</span>
            {ev.published_at && <span className="badge">{ev.published_at}</span>}
            {ev.code && <span className="badge">{ev.code}</span>}
            <span className="badge">
              {ev.hypothesis_or_fact === "fact" ? "事实层" : "假说层"}
            </span>
            {ev.supports === 0 || ev.supports === false ? (
              <span className="badge inquiry">不支持/降温</span>
            ) : null}
          </div>
          <p className="muted" style={{ margin: "8px 0 0", fontSize: 18 }}>
            {ev.excerpt || "（无摘句）"}
          </p>
        </div>
      ))}
    </div>
  )
}
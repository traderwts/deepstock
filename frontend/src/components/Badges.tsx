export function SourceBadge({ source }: { source: string }) {
  const label = source === "daily" ? "日报" : "手搜"
  return <span className="badge verified">{label}</span>
}

export function RelationBadge({ relation }: { relation: string }) {
  return <span className={`badge rel-${relation}`}>{relation}</span>
}

export function FactBadge({ kind }: { kind: string }) {
  if (kind === "inquiry") return <span className="badge inquiry">问询/证伪</span>
  if (kind === "web" || kind === "xiaozuowen")
    return <span className="badge hypothesis">舆情假说</span>
  return <span className="badge verified">已求证</span>
}
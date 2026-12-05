export function MaterialDigest({
  title,
  items,
  logs,
}: {
  title: string
  items?: any[]
  logs?: string[]
}) {
  return (
    <div className="material-digest">
      <h3 style={{ margin: "0 0 10px", fontSize: 20 }}>{title}</h3>
      {!!logs?.length && (
        <ul className="stock-intro-list" style={{ marginBottom: 12 }}>
          {logs.map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ul>
      )}
      {!items?.length ? (
        <div className="muted">本轮没有拉到可用条目（已直说，未编造）。</div>
      ) : (
        <div className="intro-stack">
          {items.slice(0, 20).map((it, i) => {
            const onlyTitle =
              it.skipped_no_text ||
              String(it.excerpt || "").startsWith("[仅标题]") ||
              it.has_body === false
            return (
              <article
                key={i}
                className="stock-intro"
                style={{ padding: "16px 18px" }}
              >
                <div className="meta-row" style={{ marginTop: 0 }}>
                  <span className="badge">{it.code || ""}</span>
                  {it.kind === "inquiry" ? (
                    <span className="badge inquiry">问询</span>
                  ) : (
                    <span className="badge verified">{it.kind || "材料"}</span>
                  )}
                  {onlyTitle ? (
                    <span className="badge inquiry">
                      {it.skip_reason || "仅标题/无文本层"}
                    </span>
                  ) : (
                    <span className="badge verified">有正文摘句</span>
                  )}
                  {it.published_at && (
                    <span className="badge">{String(it.published_at).slice(0, 10)}</span>
                  )}
                </div>
                <div className="stock-intro-title" style={{ fontSize: 18, marginTop: 8 }}>
                  {it.url ? (
                    <a href={it.url} target="_blank" rel="noreferrer">
                      {it.title || "无标题"}
                    </a>
                  ) : (
                    it.title || "无标题"
                  )}
                </div>
                <p className="stock-intro-body" style={{ marginTop: 8, fontSize: 17 }}>
                  {it.excerpt || "（无摘句）"}
                </p>
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
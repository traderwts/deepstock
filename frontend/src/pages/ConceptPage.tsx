import { useEffect, useMemo, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { api } from "../api/client"
import { SourceBadge } from "../components/Badges"
import { FishboneChart, conclusionLines } from "../components/FishboneChart"

export default function ConceptPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [data, setData] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [chainQ, setChainQ] = useState("")
  const [chainA, setChainA] = useState("")
  const [stockQ, setStockQ] = useState("")
  const [stockA, setStockA] = useState("")
  const [askCode, setAskCode] = useState("")
  const [askName, setAskName] = useState("")
  const [busy, setBusy] = useState(false)

  async function load() {
    if (!id) return
    try {
      const c = await api.getConcept(Number(id))
      setData(c)
      const first = (c.stocks || [])[0]
      if (first) {
        setAskCode(first.code || "")
        setAskName(first.name || "")
      }
    } catch (e: any) {
      setErr(e.message || String(e))
    }
  }

  useEffect(() => {
    load()
  }, [id])

  const fishStocks = useMemo(() => {
    const stocks = data?.stocks || []
    const chain = data?.chain || []
    return stocks.map((s: any) => {
      if (s.chain_layer) return s
      const hit = chain.find(
        (n: any) => s.name && String(n.name || "").includes(String(s.name).slice(0, 2))
      )
      return { ...s, chain_layer: hit?.layer || "mid" }
    })
  }, [data])

  // 与搜索页同一份结论，不做二次严谨改写
  const brief = useMemo(() => {
    const raw = (data?.conclusion || data?.definition || "").trim()
    const lines = conclusionLines(raw)
    if (lines.length) return lines.slice(0, 8)
    return raw ? [raw.slice(0, 160)] : ["暂无搜索结论"]
  }, [data])

  if (err) return <div className="banner danger">{err}</div>
  if (!data) return <div className="muted">加载中…</div>

  return (
    <div>
      {data.recent_auto_merge && (
        <div className="banner">
          已自动合并相关概念。
          <button
            className="btn"
            style={{ marginLeft: 12, minHeight: 44 }}
            type="button"
            onClick={async () => {
              await api.undoMerge(data.id)
              load()
            }}
          >
            撤销
          </button>
        </div>
      )}

      <div className="card" style={{ marginBottom: 18 }}>
        <h1 className="page-title" style={{ marginBottom: 8 }}>
          {data.canonical_name}
        </h1>
        <div className="meta-row">
          <SourceBadge source={data.source} />
          <span className="badge verified">{data.status}</span>
          <button
            className="btn"
            style={{ minHeight: 44 }}
            type="button"
            onClick={async () => {
              await api.watch(data.id, !data.watched)
              load()
            }}
          >
            {data.watched ? "取消盯盘" : "盯着"}
          </button>
          <button
            className="btn"
            style={{ minHeight: 44 }}
            type="button"
            disabled={busy}
            onClick={async () => {
              if (!window.confirm(`删除概念「${data.canonical_name}」？`)) return
              setBusy(true)
              try {
                await api.deleteConcept(data.id)
                navigate("/plaza")
              } catch (e: any) {
                setErr(e.message || String(e))
                setBusy(false)
              }
            }}
          >
            删除概念
          </button>
        </div>
        <ul className="conclusion-list" style={{ marginTop: 14 }}>
          {brief.map((b, i) => (
            <li key={i}>{b}</li>
          ))}
        </ul>
        <div className="meta-row">
          {(data.aliases || []).slice(0, 8).map((a: any) => {
            const alias = typeof a === "string" ? a : a.alias
            return (
              <span key={alias} className="badge">
                {alias}
              </span>
            )
          })}
        </div>
      </div>

      <div className="card" style={{ marginBottom: 18 }}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            flexWrap: "wrap",
          }}
        >
          <h2 style={{ fontSize: 24, margin: 0 }}>产业链</h2>
        </div>
        <FishboneChart conceptName={data.canonical_name} stocks={fishStocks} />
        {!fishStocks.length && <div className="empty">暂无成分股</div>}

        <div style={{ marginTop: 16, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
          <div className="muted" style={{ marginBottom: 8 }}>
            对产业链提问（技术用人话讲）
          </div>
          <div className="search-row">
            <input
              value={chainQ}
              onChange={(e) => setChainQ(e.target.value)}
              placeholder="例如：先进封装到底在解决什么问题？"
            />
            <button
              className="btn btn-primary"
              type="button"
              disabled={busy}
              onClick={async () => {
                if (!chainQ.trim()) return
                setBusy(true)
                setChainA("…")
                try {
                  const r = await api.askScoped({
                    scope: "chain",
                    question: chainQ.trim(),
                    concept_id: data.id,
                  })
                  setChainA(r.answer || "（无）")
                } catch (e: any) {
                  setChainA(e.message || String(e))
                } finally {
                  setBusy(false)
                }
              }}
            >
              提问
            </button>
          </div>
          {chainA && (
            <ul className="conclusion-list" style={{ marginTop: 12 }}>
              {conclusionLines(chainA).map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="card">
        <h2 style={{ fontSize: 24, marginTop: 0 }}>对股票提问</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          技术或基本面；业绩可走互联网摘要，MD&A 优先用清洗 txt。
        </p>
        <div className="meta-row" style={{ marginBottom: 10 }}>
          {(data.stocks || [])
            .filter((s: any) => String(s.code || "").replace(/\D/g, "").length === 6)
            .slice(0, 12)
            .map((s: any) => (
            <button
              key={s.code || s.name}
              type="button"
              className={`fish-chip ${askCode === s.code ? "active" : ""}`}
              onClick={() => {
                setAskCode(s.code || "")
                setAskName(s.name || "")
              }}
            >
              {s.name}
              {s.code ? <span className="code">{s.code}</span> : null}
            </button>
          ))}
        </div>
        <div className="search-row">
          <input
            value={stockQ}
            onChange={(e) => setStockQ(e.target.value)}
            placeholder={
              askName
                ? `问 ${askName}：例如 营收结构？核心技术？`
                : "先点上方一只股票"
            }
          />
          <button
            className="btn btn-primary"
            type="button"
            disabled={busy || (!askCode && !askName)}
            onClick={async () => {
              if (!stockQ.trim()) return
              setBusy(true)
              setStockA("…")
              try {
                const r = await api.askScoped({
                  scope: "stock",
                  question: stockQ.trim(),
                  concept_id: data.id,
                  code: askCode,
                  name: askName,
                })
                setStockA(r.answer || "（无）")
              } catch (e: any) {
                setStockA(e.message || String(e))
              } finally {
                setBusy(false)
              }
            }}
          >
            提问
          </button>
        </div>
        {askName && (
          <div className="muted" style={{ marginTop: 8 }}>
            当前：{askName}
            {askCode ? (
              <>
                {" "}
                <Link to={`/stocks/${askCode}`}>{askCode}</Link>
              </>
            ) : null}
          </div>
        )}
        {stockA && (
          <ul className="conclusion-list" style={{ marginTop: 12 }}>
            {conclusionLines(stockA).map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

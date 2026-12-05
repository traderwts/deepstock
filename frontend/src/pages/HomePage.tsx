import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { api, ConceptCard } from "../api/client"
import { SourceBadge } from "../components/Badges"
import { conclusionLines } from "../components/FishboneChart"

const TABS = [
  { id: "watched", label: "我盯着的" },
  { id: "today", label: "今日新进" },
  { id: "all", label: "全部" },
]

function cardBlurb(c: ConceptCard) {
  const raw = (c.conclusion || c.definition || "").trim()
  const lines = conclusionLines(raw)
  if (lines.length) return lines[0].slice(0, 72)
  return raw.slice(0, 72) || "尚无搜索结论"
}

export default function HomePage() {
  const [tab, setTab] = useState("all")
  const [items, setItems] = useState<ConceptCard[]>([])
  const [err, setErr] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)

  async function load() {
    try {
      const r = await api.listConcepts(tab)
      setItems(r.items)
      setErr(null)
    } catch (e: any) {
      setErr(String(e.message || e))
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab])

  async function onDelete(c: ConceptCard) {
    if (!window.confirm(`删除概念「${c.canonical_name}」？成分股与证据一并去掉。`)) return
    setBusyId(c.id)
    try {
      await api.deleteConcept(c.id)
      setItems((prev) => prev.filter((x) => x.id !== c.id))
    } catch (e: any) {
      setErr(String(e.message || e))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div>
      <h1 className="page-title">概念广场</h1>
      <p className="muted" style={{ fontSize: 18, marginTop: 0 }}>
        结论与搜索页一致。划选任意一句话，可点弹出的「搜索」。
      </p>
      <div className="tabs">
        {TABS.map((t) => (
          <button
            key={t.id}
            className={`tab ${tab === t.id ? "active" : ""}`}
            onClick={() => setTab(t.id)}
            type="button"
          >
            {t.label}
          </button>
        ))}
      </div>
      {err && <div className="banner danger">{err}</div>}
      {!items.length && !err ? (
        <div className="empty card">还没有概念。去「对话搜索」问一个主题即可入库。</div>
      ) : (
        <div className="grid">
          {items.map((c) => {
            const blurb = cardBlurb(c)
            return (
              <div key={c.id} className="card" style={{ position: "relative" }}>
                <Link
                  to={`/concepts/${c.id}`}
                  style={{ color: "inherit", textDecoration: "none", display: "block" }}
                >
                  <h2 style={{ fontSize: 26, marginBottom: 8, paddingRight: 72 }}>
                    {c.canonical_name}
                  </h2>
                  <p style={{ margin: "0 0 12px", fontSize: 17, lineHeight: 1.5 }}>{blurb}</p>
                  <div className="meta-row">
                    <SourceBadge source={c.source} />
                    <span className="badge">成分股 {c.stock_count}</span>
                  </div>
                </Link>
                <button
                  type="button"
                  className="btn"
                  style={{
                    position: "absolute",
                    top: 14,
                    right: 14,
                    minHeight: 40,
                    fontSize: 14,
                  }}
                  disabled={busyId === c.id}
                  onClick={() => void onDelete(c)}
                >
                  {busyId === c.id ? "删除中…" : "删除"}
                </button>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

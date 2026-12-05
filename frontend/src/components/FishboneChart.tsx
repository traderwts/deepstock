import { useMemo, useState } from "react"
import { Link } from "react-router-dom"
import { RelationBadge } from "./Badges"

export type FishStock = {
  code?: string
  name?: string
  chain_layer?: string
  layer?: string
  relation?: string
  label?: string
  chain_role?: string
  revenue_share?: string
  revenue_basis?: string
  headline?: string
  intro?: string
  evidence_points?: string[]
  why_on_list?: string
  risks?: string[]
}

const LAYER_ORDER = ["upstream", "mid", "downstream"] as const
const LAYER_LABEL: Record<string, string> = {
  upstream: "上游",
  mid: "中游",
  downstream: "下游",
}

function normalizeLayer(s: FishStock): string {
  const raw = (s.chain_layer || s.layer || "").toLowerCase()
  if (raw.includes("up") || raw === "上游") return "upstream"
  if (raw.includes("down") || raw === "下游") return "downstream"
  if (raw.includes("mid") || raw === "中游") return "mid"
  return "mid"
}

function isRawAnnouncement(text: string): boolean {
  const t = (text || "").trim()
  if (!t) return false
  if (t.includes("公告") && t.length <= 80) return true
  return /股权激励|股票期权|权益分派|利润分配|回购公司股份|股份变动|投资者网上集体接待|董事会决议|三季度报告|半年度报告/.test(
    t
  )
}

function bulletsFromStock(s: FishStock): string[] {
  const out: string[] = []
  if (s.headline && !isRawAnnouncement(s.headline)) out.push(s.headline)
  if (s.chain_role) out.push(`角色：${s.chain_role}`)
  if (s.why_on_list && !isRawAnnouncement(s.why_on_list)) out.push(`入选原因：${s.why_on_list}`)
  if (s.revenue_share && !/尚未|缺数据|未披露/.test(s.revenue_share)) {
    out.push(`营收相关：${s.revenue_share}`)
  }
  if (s.revenue_basis && !/缺数据|尚未/.test(s.revenue_basis) && !isRawAnnouncement(s.revenue_basis)) {
    out.push(`依据：${s.revenue_basis}`)
  }
  for (const p of s.evidence_points || []) {
    if (p && !isRawAnnouncement(p)) out.push(p)
  }
  for (const r of s.risks || []) {
    if (r && !isRawAnnouncement(r)) out.push(`风险/缺口：${r}`)
  }
  if (!out.length && s.intro) {
    out.push(
      ...s.intro
        .split(/[。；\n]/)
        .map((x) => x.trim())
        .filter((x) => x && !isRawAnnouncement(x))
        .slice(0, 4)
    )
  }
  if (!out.length) {
    const rel = s.relation || s.label || ""
    if (rel.includes("传说") || rel.includes("假说")) {
      out.push("目前仍是市场传闻关联，本轮没写出与概念相关的个股要点")
    } else {
      out.push("个股要点尚未生成，可对该股提问补")
    }
  }
  return out.slice(0, 6)
}

export function FishboneChart({
  conceptName,
  stocks,
  selectable,
  selected,
  onToggle,
}: {
  conceptName?: string
  stocks: FishStock[]
  selectable?: boolean
  selected?: Record<string, boolean>
  onToggle?: (key: string) => void
}) {
  const [activeKey, setActiveKey] = useState<string | null>(null)

  const keyed = useMemo(() => {
    const junk = /公开信息|上市公司|信息披露|资料来源|概念股|产业链|相关的|布局/
    return stocks
      .filter((s) => {
        const name = (s.name || "").trim()
        const code = (s.code || "").replace(/\D/g, "")
        // 鱼骨只展示能定位到的 A 股：必须有 6 位代码
        if (code.length !== 6) return false
        if (!name || junk.test(name) || name.length > 8) return false
        if (/^(些|的|与|和|等)/.test(name)) return false
        return true
      })
      .map((s, i) => {
        const key = `${s.code || ""}|${s.name || ""}|${i}`
        return { key, stock: s, layer: normalizeLayer(s) }
      })
  }, [stocks])

  const byLayer = useMemo(() => {
    const map: Record<string, typeof keyed> = {
      upstream: [],
      mid: [],
      downstream: [],
    }
    for (const item of keyed) {
      map[item.layer].push(item)
    }
    return map
  }, [keyed])

  const active = keyed.find((x) => x.key === activeKey)

  return (
    <div className="fishbone">
      <div className="fishbone-spine">
        <div className="fishbone-col">
          <h4>上游</h4>
          <div className="fishbone-chips">
            {byLayer.upstream.map(({ key, stock }) => (
              <Chip
                key={key}
                stock={stock}
                chipKey={key}
                active={activeKey === key}
                dim={selectable && selected?.[key] === false}
                selectable={selectable}
                checked={selected?.[key] !== false}
                onSelect={() => setActiveKey(key)}
                onToggle={() => onToggle?.(key)}
              />
            ))}
            {!byLayer.upstream.length && <span className="muted">暂无</span>}
          </div>
        </div>
        <div className="fishbone-center">
          <div className="fishbone-hub">{conceptName || "概念"}</div>
        </div>
        <div className="fishbone-col">
          <h4>下游</h4>
          <div className="fishbone-chips">
            {byLayer.downstream.map(({ key, stock }) => (
              <Chip
                key={key}
                stock={stock}
                chipKey={key}
                active={activeKey === key}
                dim={selectable && selected?.[key] === false}
                selectable={selectable}
                checked={selected?.[key] !== false}
                onSelect={() => setActiveKey(key)}
                onToggle={() => onToggle?.(key)}
              />
            ))}
            {!byLayer.downstream.length && <span className="muted">暂无</span>}
          </div>
        </div>
      </div>

      <div className="fishbone-col">
        <h4>中游</h4>
        <div className="fishbone-chips">
          {byLayer.mid.map(({ key, stock }) => (
            <Chip
              key={key}
              stock={stock}
              chipKey={key}
              active={activeKey === key}
              dim={selectable && selected?.[key] === false}
              selectable={selectable}
              checked={selected?.[key] !== false}
              onSelect={() => setActiveKey(key)}
              onToggle={() => onToggle?.(key)}
            />
          ))}
          {!byLayer.mid.length && <span className="muted">暂无</span>}
        </div>
      </div>

      {active && (
        <div className="stock-detail-panel">
          <div className="meta-row" style={{ marginBottom: 8 }}>
            <strong style={{ fontSize: 18 }}>
              {active.stock.name || "未知名"}
              {active.stock.code ? (
                <>
                  {" "}
                  <Link to={`/stocks/${active.stock.code}`}>{active.stock.code}</Link>
                </>
              ) : null}
            </strong>
            <span className="badge">{LAYER_LABEL[active.layer] || active.layer}</span>
            {active.stock.relation && <RelationBadge relation={active.stock.relation} />}
            {active.stock.label && (
              <span
                className={`badge ${
                  String(active.stock.label).includes("假说") ? "hypothesis" : "verified"
                }`}
              >
                {active.stock.label}
              </span>
            )}
          </div>
          <ul className="conclusion-list">
            {bulletsFromStock(active.stock).map((b, i) => (
              <li key={i}>{b}</li>
            ))}
          </ul>
        </div>
      )}

      {!active && !!stocks.length && (
        <p className="gate-hint">点击上方公司查看结论要点{selectable ? "；勾选保留后再继续求证" : ""}。</p>
      )}
    </div>
  )
}

function Chip({
  stock,
  chipKey,
  active,
  dim,
  selectable,
  checked,
  onSelect,
  onToggle,
}: {
  stock: FishStock
  chipKey: string
  active?: boolean
  dim?: boolean
  selectable?: boolean
  checked?: boolean
  onSelect: () => void
  onToggle: () => void
}) {
  return (
    <button
      type="button"
      className={`fish-chip ${active ? "active" : ""} ${dim ? "dim" : ""}`}
      onClick={onSelect}
      title={stock.chain_role || stock.headline || stock.name}
    >
      {selectable && (
        <input
          type="checkbox"
          checked={checked !== false}
          onChange={(e) => {
            e.stopPropagation()
            onToggle()
          }}
          onClick={(e) => e.stopPropagation()}
          style={{ width: 16, height: 16, marginRight: 6, verticalAlign: "middle" }}
          aria-label={`保留 ${chipKey}`}
        />
      )}
      {stock.name || "未知名"}
      {stock.code ? <span className="code">{stock.code}</span> : null}
    </button>
  )
}

export function conclusionLines(text?: string): string[] {
  if (!text) return []
  const lines = text
    .split(/\n+/)
    .map((l) => l.replace(/^[\s\-*•、\d.、]+/, "").trim())
    .filter(Boolean)
  if (lines.length >= 2) return lines.slice(0, 8)
  return text
    .split(/[。；]/)
    .map((x) => x.trim())
    .filter((x) => x.length >= 6)
    .slice(0, 6)
}

export { LAYER_ORDER }

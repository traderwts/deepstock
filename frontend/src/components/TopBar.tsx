import { FormEvent, useState } from "react"
import { Link, NavLink, useNavigate } from "react-router-dom"

type Props = {
  onSearchSubmit: (query: string) => void
  onDaily: () => void
  busy?: boolean
}

export function TopBar({ onSearchSubmit, onDaily, busy }: Props) {
  const [q, setQ] = useState("")
  const navigate = useNavigate()

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    const input = form.elements.namedItem("q") as HTMLInputElement | null
    const query = (input?.value || q).trim()
    if (!query) return
    setQ(query)
    onSearchSubmit(query)
  }

  return (
    <header className="topbar">
      <div>
        <div className="brand">
          <Link to="/" style={{ color: "inherit", textDecoration: "none" }}>
            Deep<span>Stock</span>
          </Link>
        </div>
        <div className="nav-links" style={{ marginTop: 10 }}>
          <NavLink to="/" end>
            概念广场
          </NavLink>
          <NavLink to="/merges">待确认合并</NavLink>
          <NavLink to="/daily">今日摘要</NavLink>
        </div>
      </div>
      <button className="btn" type="button" onClick={onDaily} disabled={busy}>
        今日更新
      </button>
      <form className="search-row" onSubmit={submit}>
        <input
          name="q"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="输入概念、别名、代码或简称，立刻搜索并入库"
          aria-label="搜索"
        />
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? "搜索中…" : "搜索并入库"}
        </button>
        <button
          className="btn"
          type="button"
          onClick={() => {
            const query = q.trim()
            if (query) navigate(`/search?q=${encodeURIComponent(query)}`)
          }}
        >
          全站检索
        </button>
      </form>
    </header>
  )
}
import { Link, NavLink } from "react-router-dom"

export function ChatNav({
  onDaily,
  busy,
}: {
  onDaily: () => void
  busy?: boolean
}) {
  return (
    <header className="chat-nav">
      <Link to="/" className="brand" style={{ textDecoration: "none", color: "inherit" }}>
        Deep<span>Stock</span>
      </Link>
      <nav className="nav-links">
        <NavLink to="/" end>
          对话搜索
        </NavLink>
        <NavLink to="/plaza">概念广场</NavLink>
        <NavLink to="/merges">待确认合并</NavLink>
        <NavLink to="/daily">今日摘要</NavLink>
      </nav>
      <button className="btn" type="button" onClick={onDaily} disabled={busy} style={{ minHeight: 48 }}>
        今日更新
      </button>
    </header>
  )
}
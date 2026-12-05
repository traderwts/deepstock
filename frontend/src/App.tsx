import { useState } from "react"
import { Route, Routes, useLocation, useNavigate } from "react-router-dom"
import { api } from "./api/client"
import { ChatNav } from "./components/ChatNav"
import { SelectionSearch } from "./components/SelectionSearch"
import ChatPage from "./pages/ChatPage"
import ConceptPage from "./pages/ConceptPage"
import DailyPage from "./pages/DailyPage"
import HomePage from "./pages/HomePage"
import MergesPage from "./pages/MergesPage"
import SearchPage from "./pages/SearchPage"
import StockPage from "./pages/StockPage"

export default function App() {
  const navigate = useNavigate()
  const location = useLocation()
  const isChat = location.pathname === "/"
  const [busy, setBusy] = useState(false)
  const [banner, setBanner] = useState<string | null>(null)

  async function onDaily() {
    setBusy(true)
    setBanner("正在跑今日更新（韭研公社）…")
    try {
      await api.dailyRun()
      navigate("/daily")
      setBanner(null)
    } catch (err: any) {
      setBanner(`今日更新失败：${err.message || err}`)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={isChat ? "shell chat-layout" : "shell"}>
      <ChatNav onDaily={onDaily} busy={busy} />
      {banner && <div className="banner danger">{banner}</div>}
      <Routes>
        <Route path="/" element={<ChatPage />} />
        <Route path="/plaza" element={<HomePage />} />
        <Route path="/concepts/:id" element={<ConceptPage />} />
        <Route path="/stocks/:code" element={<StockPage />} />
        <Route path="/merges" element={<MergesPage />} />
        <Route path="/daily" element={<DailyPage />} />
        <Route path="/search" element={<SearchPage />} />
      </Routes>
      <SelectionSearch />
    </div>
  )
}

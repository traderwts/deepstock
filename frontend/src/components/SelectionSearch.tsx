import { useEffect, useState } from "react"
import { useNavigate } from "react-router-dom"

type Pos = { top: number; left: number; text: string }

function selectedText(): string {
  const sel = window.getSelection()
  if (!sel || sel.isCollapsed || sel.rangeCount === 0) return ""
  const text = (sel.toString() || "").replace(/\s+/g, " ").trim()
  if (text.length < 2 || text.length > 200) return ""
  const node = sel.anchorNode
  const el =
    node?.nodeType === Node.ELEMENT_NODE
      ? (node as Element)
      : node?.parentElement
  if (el?.closest("textarea, input, [contenteditable='true'], .selection-search-btn")) {
    return ""
  }
  return text
}

function selectionAnchor(): { top: number; left: number } | null {
  const sel = window.getSelection()
  if (!sel || sel.rangeCount === 0) return null
  const rect = sel.getRangeAt(0).getBoundingClientRect()
  if (!rect || (rect.width === 0 && rect.height === 0)) return null
  return {
    top: Math.max(12, rect.top - 10),
    left: Math.min(window.innerWidth - 24, Math.max(24, rect.left + rect.width / 2)),
  }
}

/** 划词高亮后弹出「搜索」；点击跳转对话搜索。 */
export function SelectionSearch() {
  const navigate = useNavigate()
  const [pos, setPos] = useState<Pos | null>(null)

  useEffect(() => {
    const onUp = () => {
      window.setTimeout(() => {
        const text = selectedText()
        const anchor = selectionAnchor()
        if (!text || !anchor) {
          setPos(null)
          return
        }
        setPos({ ...anchor, text })
      }, 10)
    }
    const hide = () => setPos(null)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") hide()
    }
    document.addEventListener("mouseup", onUp)
    document.addEventListener("touchend", onUp)
    document.addEventListener("scroll", hide, true)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("mouseup", onUp)
      document.removeEventListener("touchend", onUp)
      document.removeEventListener("scroll", hide, true)
      document.removeEventListener("keydown", onKey)
    }
  }, [])

  if (!pos) return null

  return (
    <button
      type="button"
      className="selection-search-btn"
      style={{ top: pos.top, left: pos.left }}
      onMouseDown={(e) => {
        e.preventDefault()
        e.stopPropagation()
      }}
      onClick={() => {
        const q = pos.text.slice(0, 200)
        setPos(null)
        window.getSelection()?.removeAllRanges()
        navigate(`/?q=${encodeURIComponent(q)}&t=${Date.now()}`)
      }}
    >
      搜索「{pos.text.length > 12 ? `${pos.text.slice(0, 12)}…` : pos.text}」
    </button>
  )
}

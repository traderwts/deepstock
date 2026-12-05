import { FormEvent, useEffect, useRef, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { api } from "../api/client"
import { FishboneChart, conclusionLines } from "../components/FishboneChart"
import { ThinkingProgress } from "../components/ThinkingProgress"

type Msg = {
  id: string
  role: "user" | "assistant" | "system"
  text?: string
  stage?: string
  conceptId?: number
  conceptName?: string
  intros?: any[]
  thinking?: boolean
}

type ProgressState = {
  progress: number
  label: string
  stage: string
  message: string
} | null

function uid() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

async function pollUntil(
  runId: number,
  done: (run: any) => boolean,
  onTick: (run: any) => void,
  {
    // 绝对上限：名单长时公告/财报本来就要十几二十分钟
    absoluteMs = 45 * 60 * 1000,
    // 只有「进度长时间完全不动」才判挂死
    idleMs = 12 * 60 * 1000,
  } = {}
) {
  const start = Date.now()
  let lastBeat = Date.now()
  let lastSig = ""
  while (Date.now() - start < absoluteMs) {
    const run = await api.getRun(runId)
    onTick(run)
    if (done(run) || run.status === "error" || run.stage === "error") return run
    const sig = `${run.status}|${run.stage}|${run.progress}|${run.progress_label}|${run.message}`
    if (sig !== lastSig) {
      lastSig = sig
      lastBeat = Date.now()
    } else if (Date.now() - lastBeat > idleMs) {
      throw new Error(
        `进度已超过 ${Math.round(idleMs / 60000)} 分钟无更新（停在 ${run.progress_label || run.stage || "未知"}）。后台可能卡住，可缩小名单后重试。`
      )
    }
    await new Promise((r) => setTimeout(r, 1200))
  }
  throw new Error("整轮超过 45 分钟仍未完成。后台若仍在跑，刷新后可看概念页；或缩小主题再搜。")
}

function mergeChainOntoIntros(intros: any[], chainNodes: any[]) {
  if (!intros?.length) return intros || []
  return intros.map((s) => {
    if (s.chain_layer || s.layer) return s
    const name = s.name || ""
    const hit = (chainNodes || []).find(
      (n) => name && String(n.name || "").includes(name.slice(0, 2))
    )
    return hit ? { ...s, chain_layer: hit.layer } : { ...s, chain_layer: s.chain_layer || "mid" }
  })
}

export default function ChatPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [messages, setMessages] = useState<Msg[]>([
    {
      id: "welcome",
      role: "assistant",
      text: "输入主题搜索；也可划选一句话，点弹出的「搜索」。过程只看进度；结果是分点结论 + 鱼骨图。",
    },
  ])
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState<ProgressState>(null)
  const threadRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const busyRef = useRef(false)
  const bootQ = useRef<string | null>(null)

  useEffect(() => {
    busyRef.current = busy
  }, [busy])

  useEffect(() => {
    const el = threadRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, busy, progress])

  // 划词搜索 / 外部 ?q=（t 用于同词再搜）
  useEffect(() => {
    const q = (searchParams.get("q") || "").trim()
    const t = searchParams.get("t") || ""
    const key = q ? `${q}::${t}` : ""
    if (!q || bootQ.current === key) return
    bootQ.current = key
    setSearchParams({}, { replace: true })
    void send(q)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams])

  function push(msg: Msg) {
    setMessages((prev) => [...prev, msg])
  }

  function applyProgress(run: any) {
    setProgress({
      progress: Number(run.progress || 0),
      label: run.progress_label || "",
      stage: run.stage || "",
      message: run.message || "",
    })
  }

  async function send(query: string) {
    const q = query.trim()
    if (!q || busyRef.current) return
    setBusy(true)
    busyRef.current = true
    setProgress({ progress: 4, label: "理解问题", stage: "route", message: "理解问题…" })
    push({ id: uid(), role: "user", text: q })
    const thinkId = uid()
    push({ id: thinkId, role: "assistant", stage: "progress", thinking: true })
    try {
      const routed = await api.ask(q)
      if (routed.action === "answer_only" || !routed.need_hypothesis_gate) {
        setMessages((prev) => prev.filter((m) => m.id !== thinkId))
        setProgress(null)
        push({
          id: uid(),
          role: "assistant",
          stage: "answer",
          text: routed.answer || "（无结论）",
        })
        return
      }

      const searchQ = (routed.search_query || q).trim()
      setProgress({ progress: 12, label: "检索并求证", stage: "search", message: "检索并求证中…" })
      const started = await api.searchStart(searchQ, false)
      const runId = started.run_id
      const run = await pollUntil(
        runId,
        (r) => r.status === "done" || r.stage === "done",
        applyProgress
      )
      if (run.status === "error" || run.stage === "error") {
        throw new Error(run.message || "求证失败")
      }
      const result = run.result || {}
      const hypo = result.hypothesis || {}
      let doneText = routed.answer || result.assistant_summary || ""
      try {
        const fin = await api.askFinalize({
          question: q,
          mode: routed.mode || "concept_stocks",
          free_weight: Number(routed.free_weight || 0.25),
          strict_weight: Number(routed.strict_weight || 0.75),
          free_draft: routed.free_draft || "",
          phase: "materials",
          payload: result,
        })
        if (fin.answer) doneText = fin.answer
      } catch {
        /* keep */
      }

      if (result.concept_id && doneText) {
        try {
          await api.saveConclusion(result.concept_id, doneText)
        } catch {
          /* ignore */
        }
      }

      const intros = mergeChainOntoIntros(
        result.intros || hypo.intros || [],
        result.concept?.chain || hypo.chain || []
      )
      setMessages((prev) => prev.filter((m) => m.id !== thinkId))
      setProgress(null)
      push({
        id: uid(),
        role: "assistant",
        stage: "done",
        conceptId: result.concept_id,
        conceptName:
          result.concept?.canonical_name || hypo.canonical_name || searchQ,
        text: doneText,
        intros,
      })
    } catch (err: any) {
      setProgress(null)
      setMessages((prev) => prev.filter((m) => m.id !== thinkId))
      push({ id: uid(), role: "system", text: `失败：${err.message || err}` })
    } finally {
      setBusy(false)
      busyRef.current = false
    }
  }

  function takeComposerValue() {
    const el = inputRef.current
    const q = (el?.value || "").trim()
    if (el) el.value = ""
    return q
  }

  return (
    <div className="chat-shell">
      <div className="chat-thread" ref={threadRef}>
        {messages.map((m) => (
          <div key={m.id} className={`chat-msg ${m.role}`}>
            {m.role === "user" && m.text && <div className="chat-bubble">{m.text}</div>}
            {m.role === "system" && m.text && (
              <div className="banner danger" style={{ margin: 0 }}>
                {m.text}
              </div>
            )}
            {m.role === "assistant" && m.thinking && progress && (
              <ThinkingProgress
                progress={progress.progress}
                label={progress.label}
                stage={progress.stage}
                message={progress.message}
              />
            )}
            {m.role === "assistant" && !m.thinking && (m.text || m.intros?.length) && (
              <div className="result-card">
                {!!conclusionLines(m.text).length && (
                  <>
                    <h3>结论</h3>
                    <ul className="conclusion-list">
                      {conclusionLines(m.text).map((line, i) => (
                        <li key={i}>{line}</li>
                      ))}
                    </ul>
                  </>
                )}
                {!!m.intros?.length && (
                  <>
                    <h3 style={{ marginTop: 8 }}>产业链</h3>
                    <FishboneChart conceptName={m.conceptName} stocks={m.intros} />
                  </>
                )}
                {m.conceptId && (
                  <div style={{ marginTop: 14, fontSize: 16 }}>
                    <Link to={`/concepts/${m.conceptId}`}>打开概念页</Link>
                    <span className="muted"> · </span>
                    <Link to="/plaza">概念广场</Link>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
        {busy && !progress && (
          <div className="chat-msg assistant">
            <ThinkingProgress progress={2} label="准备中" message="准备中…" />
          </div>
        )}
      </div>

      <form
        className="chat-composer"
        onSubmit={(e: FormEvent<HTMLFormElement>) => {
          e.preventDefault()
          const q = takeComposerValue()
          if (q) void send(q)
        }}
      >
        <textarea
          ref={inputRef}
          name="q"
          rows={2}
          disabled={busy}
          defaultValue=""
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault()
              if (busy) return
              const q = takeComposerValue()
              if (q) void send(q)
            }
          }}
          placeholder="输入主题搜索；划选文字可点「搜索」"
        />
        <button className="btn btn-primary" type="submit" disabled={busy}>
          发送
        </button>
      </form>
    </div>
  )
}

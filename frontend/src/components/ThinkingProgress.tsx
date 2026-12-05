const STEPS = [
  { key: "route", match: /route|ask|boot/, label: "理解问题" },
  { key: "web", match: /web|shell|search/, label: "检索材料" },
  { key: "thinking", match: /thinking|L[1-6]|hypothesis/, label: "分层理解" },
  { key: "merge", match: /merge/, label: "合并入库" },
  { key: "announcements", match: /announce/, label: "公告收窄" },
  { key: "filings", match: /filing/, label: "财报求证" },
  { key: "intros", match: /intro|done/, label: "个股要点" },
] as const

function activeIndex(stage: string, progress: number): number {
  const s = (stage || "").toLowerCase()
  for (let i = STEPS.length - 1; i >= 0; i--) {
    if (STEPS[i].match.test(s)) return i
  }
  if (progress >= 97) return 6
  if (progress >= 93) return 5
  if (progress >= 85) return 4
  if (progress >= 75) return 3
  if (progress >= 20) return 2
  if (progress >= 8) return 1
  return 0
}

/** 用户侧进度：百分比 + 当前步骤 + 明细文案。 */
export function ThinkingProgress({
  progress = 0,
  label = "",
  stage = "",
  message = "",
}: {
  progress?: number
  label?: string
  stage?: string
  message?: string
}) {
  const pct = Math.max(0, Math.min(100, Number(progress) || 0))
  const idx = activeIndex(stage, pct)
  const detail = message || label || "处理中…"

  return (
    <div className="think-progress">
      <div className="think-progress-head">
        <span className="think-pulse" aria-hidden />
        <strong>进行中</strong>
        <span className="muted think-now">{STEPS[idx]?.label}</span>
        <span className="think-pct">{pct.toFixed(0)}%</span>
      </div>
      <div className="think-bar-track">
        <div className="think-bar-fill" style={{ width: `${pct}%` }} />
      </div>
      <p className="think-detail">{detail}</p>
      <ol className="think-steps">
        {STEPS.map((step, i) => {
          const state = i < idx ? "done" : i === idx ? "on" : ""
          return (
            <li key={step.key} className={`think-step ${state}`}>
              <span className="think-step-dot" />
              {step.label}
            </li>
          )
        })}
      </ol>
    </div>
  )
}

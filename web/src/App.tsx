import { useEffect, useState } from "react"
import Detail from "./Detail"
import Results from "./Results"
import { Analysis, getAnalysis, postAnalysis } from "./api"
import { BorderBeam } from "./components/border-beam"
import { DotPattern } from "./components/dot-pattern"

type View =
  | { k: "home" }
  | { k: "progress"; id: string; repo: string }
  | { k: "results" }
  | { k: "detail"; sha: string }

const STEP_KEYS = ["queued", "cloning", "extracting", "scoring"] as const
const STAGES: Record<string, string> = {
  queued: "queued…",
  cloning: "cloning repository…",
  extracting: "extracting features…",
  scoring: "scoring risk…",
  done: "done",
}

export default function App() {
  const [view, setView] = useState<View>({ k: "home" })
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [url, setUrl] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const { id } = await postAnalysis(url.trim())
      setView({ k: "progress", id, repo: url.trim() })
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (view.k === "progress")
    return (
      <Progress
        id={view.id}
        repo={view.repo}
        onDone={(a) => {
          setAnalysis(a)
          setView({ k: "results" })
        }}
        onBack={() => setView({ k: "home" })}
      />
    )

  if (view.k === "results" && analysis)
    return (
      <Results
        analysis={analysis}
        onOpen={(sha) => setView({ k: "detail", sha })}
        onBack={() => {
          setAnalysis(null)
          setView({ k: "home" })
        }}
      />
    )

  if (view.k === "detail" && analysis)
    return (
      <Detail
        id={analysis.id}
        sha={view.sha}
        onBack={() => setView({ k: "results" })}
      />
    )

  return (
    <main className="center">
      <DotPattern className="home-pattern" />
      <h1>Faultline</h1>
      <p className="muted">Predict defect risk in a public repository's commits.</p>
      <form onSubmit={submit} className="row">
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://github.com/owner/repo"
          autoFocus
        />
        <button disabled={busy || !url.trim()}>{busy ? "Starting…" : "Analyze"}</button>
      </form>
      {error && <p className="err">{error}</p>}
      <p className="muted small">
        try <button type="button" className="link" onClick={() => setUrl("https://github.com/octocat/Hello-World")}>octocat/Hello-World</button>
      </p>
      <p className="muted small">
        Newest 10,000 non-merge commits. SZZ-style labels. Triage order only, never a merge gate.
      </p>
    </main>
  )
}

function Progress({
  id,
  repo,
  onDone,
  onBack,
}: {
  id: string
  repo: string
  onDone: (a: Analysis) => void
  onBack: () => void
}) {
  const [stage, setStage] = useState("queued")
  const [failed, setFailed] = useState<string | null>(null)

  useEffect(() => {
    let stop = false
    let timer = 0
    const poll = async () => {
      // skip fetches while hidden; resume on next timer tick (frontend.md low-end rule)
      if (!document.hidden && !stop) {
        try {
          const a = await getAnalysis(id)
          if (stop) return
          if (a.status === "done") return onDone(a)
          if (a.status === "failed") return setFailed(a.error ?? "analysis failed")
          setStage(a.stage)
        } catch {
          /* transient network error — keep polling */
        }
      }
      if (!stop) timer = window.setTimeout(poll, 1000)
    }
    void poll()
    return () => {
      stop = true
      window.clearTimeout(timer)
    }
  }, [id, onDone])

  if (failed)
    return (
      <main className="center">
        <div className="progress-card">
          <h1>Analysis failed</h1>
          <p className="err">{failed}</p>
          <button onClick={onBack}>Back</button>
        </div>
      </main>
    )

  const current = STEP_KEYS.indexOf((stage as (typeof STEP_KEYS)[number]))

  return (
    <main className="center">
      <div className="progress-card">
        <BorderBeam duration={6} colorFrom="#5aa9e6" colorTo="#5fc98a" size={90} />
        <h1>Analyzing</h1>
        <p className="mono">{repo}</p>
        <ol className="steps" aria-live="polite">
          {STEP_KEYS.map((k, i) => (
            <li key={k} className={i < current ? "done" : i === current ? "current" : ""}>
              <span className="dot" aria-hidden="true" />
              {STAGES[k].replace("…", "")}
            </li>
          ))}
        </ol>
        <p className="stage">{STAGES[stage] ?? stage}</p>
        <button className="ghost" onClick={onBack}>
          Leave
        </button>
      </div>
    </main>
  )
}

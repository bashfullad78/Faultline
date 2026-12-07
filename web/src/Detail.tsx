import { useEffect, useState } from "react"
import { CommitDetail, getCommit } from "./api"
import { NumberTicker } from "./components/number-ticker"

export default function Detail({
  id,
  sha,
  onBack,
}: {
  id: string
  sha: string
  onBack: () => void
}) {
  const [c, setC] = useState<CommitDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let stop = false
    getCommit(id, sha)
      .then((d) => {
        if (!stop) setC(d)
      })
      .catch((e: Error) => {
        if (!stop) setError(e.message)
      })
    return () => {
      stop = true
    }
  }, [id, sha])

  if (error)
    return (
      <main className="center">
        <p className="err">{error}</p>
        <button onClick={onBack}>Back</button>
      </main>
    )
  if (!c)
    return (
      <main>
        <div className="skeleton-rows" aria-hidden="true">
          <div className="skeleton" style={{ width: "40%" }} />
          <div className="skeleton" style={{ width: "75%" }} />
          <div className="skeleton" style={{ width: "30%" }} />
          <div className="skeleton" style={{ width: "60%" }} />
        </div>
        <span className="muted" role="status">loading…</span>
      </main>
    )

  const maxAbs = c.factors ? Math.max(...c.factors.map((f) => Math.abs(f.contribution)), 1e-9) : 1

  return (
    <main>
      <div className="head">
        <button className="ghost" onClick={onBack}>
          ← results
        </button>
        <h1 className="mono">{c.sha.slice(0, 10)}</h1>
        {c.risk_band && <span className={`band ${c.risk_band}`}>{c.risk_band} risk</span>}
      </div>

      <p className="subject">{c.subject}</p>
      <p className="muted small">
        {c.author} · {c.ts.slice(0, 10)} · +{c.insertions}/−{c.deletions} · {c.files_changed}{" "}
        files · hotspot freq {c.max_prior_file_freq}
      </p>
      <p className="score-big">
        {c.risk_score == null ? (
          "not scored"
        ) : (
          <NumberTicker
            value={c.risk_score}
            decimalPlaces={3}
            className="score-big text-[var(--accent)]"
          />
        )}
      </p>

      {c.factors ? (
        <section>
          <h2>Risk factors</h2>
          <div className="bars">
            {c.factors.map((f) => (
              <div className="factor" key={f.feature}>
                <span className="fname">{f.feature}</span>
                <span className="fval mono">= {f.value}</span>
                <span className="track">
                  <span
                    className={`fill ${f.contribution >= 0 ? "pos" : "neg"}`}
                    style={{ width: `${(Math.abs(f.contribution) / maxAbs) * 100}%` }}
                  />
                </span>
                <span className={`fcon mono ${f.contribution >= 0 ? "pos" : "neg"}`}>
                  {f.contribution >= 0 ? "+" : ""}
                  {f.contribution.toFixed(2)}
                </span>
              </div>
            ))}
          </div>
          <p className="muted small">
            contribution to log-odds; red bars raise risk, green bars lower it. SZZ-style
            labels — triage only, never a merge gate.
          </p>
        </section>
      ) : (
        <p className="muted">
          No score: this commit is in the training range or history was too short/small. The
          model only scores the newest 20% to avoid leaking future information.
        </p>
      )}
    </main>
  )
}

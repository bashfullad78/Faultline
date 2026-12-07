import { useEffect, useState } from "react"
import { Analysis, CommitRow, Page, getCommits } from "./api"
import { NumberTicker } from "./components/number-ticker"

function Metric({ label, value, decimals, accent = true }: {
  label: string
  value: unknown
  decimals: number
  accent?: boolean
}) {
  if (typeof value !== "number") return <span className="chip">{label} —</span>
  return (
    <span className="chip">
      {label}{" "}
      <NumberTicker
        value={value}
        decimalPlaces={decimals}
        className={accent ? "text-[var(--accent)]" : "text-[var(--text)]"}
      />
    </span>
  )
}

export default function Results({
  analysis,
  onOpen,
  onBack,
}: {
  analysis: Analysis
  onOpen: (sha: string) => void
  onBack: () => void
}) {
  const [sort, setSort] = useState<"risk" | "date">("risk")
  const [top20, setTop20] = useState(false)
  const [page, setPage] = useState(1)
  const [data, setData] = useState<Page | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let stop = false
    setError(null)
    getCommits(analysis.id, page, sort, top20 ? 20 : undefined)
      .then((d) => {
        if (!stop) setData(d)
      })
      .catch((e: Error) => {
        if (!stop) setError(e.message)
      })
    return () => {
      stop = true
    }
  }, [analysis.id, page, sort, top20])

  const m = analysis.metrics ?? {}
  const totalPages = Math.max(1, Math.ceil((data?.total ?? 0) / (data?.size ?? 50)))

  return (
    <main>
      <header className="head">
        <button className="ghost" onClick={onBack}>
          ← New analysis
        </button>
        <h1 className="mono">{analysis.repo}</h1>
        {m.status === "ok" && (
          <span className="chips">
            <Metric label="PR-AUC" value={m.pr_auc} decimals={3} />
            <Metric label="recall@top20" value={m.defect_recall_top20} decimals={3} />
            <Metric label="commits" value={m.n} decimals={0} accent={false} />
          </span>
        )}
        {m.status && m.status !== "ok" && <span className="chip warn">{String(m.status)}</span>}
      </header>

      <div className="controls">
        <label>
          <input
            type="checkbox"
            checked={top20}
            onChange={(e) => {
              setTop20(e.target.checked)
              setPage(1)
            }}
          />
          top 20% only
        </label>
        <select
          value={sort}
          onChange={(e) => {
            setSort(e.target.value as "risk" | "date")
            setPage(1)
          }}
        >
          <option value="risk">by risk</option>
          <option value="date">by date</option>
        </select>
        <span className="muted small">{data?.total ?? 0} commits</span>
      </div>

      {error && <p className="err">{error}</p>}

      {!data && !error && (
        <div className="skeleton-rows" aria-hidden="true">
          {Array.from({ length: 8 }, (_, i) => (
            <div className="skeleton" key={i} style={{ opacity: 1 - i * 0.09 }} />
          ))}
        </div>
      )}

      {data && (
      <table>
        <thead>
          <tr>
            <th>commit</th>
            <th>date</th>
            <th>author</th>
            <th className="num">churn</th>
            <th className="num">files</th>
            <th className="num">risk</th>
          </tr>
        </thead>
        <tbody>
          {(data?.items ?? []).map((c: CommitRow) => (
            <tr key={c.sha} onClick={() => onOpen(c.sha)} tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && onOpen(c.sha)}>
              <td className="mono" title={c.subject}>
                {c.sha.slice(0, 8)}
              </td>
              <td>{date(c.ts)}</td>
              <td>{c.author}</td>
              <td className="num">
                +{c.insertions}/−{c.deletions}
              </td>
              <td className="num">{c.files_changed}</td>
              <td className="num score">{c.risk_score == null ? "—" : c.risk_score.toFixed(3)}</td>
            </tr>
          ))}
          {data && data.items.length === 0 && (
            <tr>
              <td colSpan={6} className="muted center-cell">
                no commits{top20 ? " scored (top-20% filter)" : ""}
              </td>
            </tr>
          )}
        </tbody>
      </table>
      )}

      <div className="controls pager">
        <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
          prev
        </button>
        <span className="muted small">
          page {page} / {totalPages}
        </span>
        <button disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
          next
        </button>
      </div>
    </main>
  )
}

const date = (ts: string) => ts.slice(0, 10)

export const API: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000"

export type Analysis = {
  id: string
  repo: string
  status: string
  stage: string
  error: string | null
  metrics: Record<string, number | string | null> | null
  created_at: string
}

export type CommitRow = {
  sha: string
  author: string
  subject: string
  ts: string
  files_changed: number
  insertions: number
  deletions: number
  max_prior_file_freq: number
  risk_score: number | null
}

export type Factor = { feature: string; value: number; contribution: number }

export type CommitDetail = CommitRow & {
  risk_band: string | null
  factors: Factor[] | null
}

export type Page = { total: number; page: number; size: number; items: CommitRow[] }

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(API + path, init)
  if (!r.ok) {
    let detail = r.statusText
    try {
      detail = (await r.json()).detail ?? detail
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail)
  }
  return r.json()
}

export const postAnalysis = (url: string) =>
  req<{ id: string; status: string }>("/analyses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  })

export const getAnalysis = (id: string) => req<Analysis>(`/analyses/${id}`)

export const getCommits = (id: string, page: number, sort: string, topPct?: number) => {
  const q = new URLSearchParams({ page: String(page), sort })
  if (topPct) q.set("top_pct", String(topPct))
  return req<Page>(`/analyses/${id}/commits?${q}`)
}

export const getCommit = (id: string, sha: string) =>
  req<CommitDetail>(`/analyses/${id}/commits/${sha}`)

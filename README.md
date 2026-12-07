# Faultline

Paste a public GitHub/GitLab/Bitbucket repository URL and get its newest commits ranked
by estimated defect risk, with per-commit factor attribution.

Faultline is a small end-to-end system: a hardened Git clone, history-derived features,
per-repository logistic regression, an API with a real queue, and a React dashboard. It
is built to run CPU-only on a low-end machine: no GPU, no LLM API, no pandas, no Docker.

**Use it to order review effort. Never use it as a merge gate.** The labels are
SZZ-style and approximate; the limitations are below.

![Results screen](docs/img/results.png)

## What it does

1. Validates a repository URL against an https-only, 3-host allowlist.
2. Bare-clones the repo with hooks, submodules, LFS smudge and ext/file protocols disabled.
3. Extracts the newest ≤10,000 non-merge commits, oldest first:
   files changed, insertions, deletions, prior file-change frequency, author, timestamp,
   subject, and touched paths.
4. Labels earlier commits with **file-level SZZ**: a later commit whose subject says
   fix/bug/patch marks the previous commit touching the same files as the likely defect
   introduction.
5. Trains a class-weighted logistic regression on the oldest 80% and scores only the
   newest 20%, so no commit is scored with future features.
6. Shows the ranked list and, for each commit, signed log-odds contributions per feature.

## Screenshots

| Home | Progress |
|---|---|
| ![Home](docs/img/home.png) | ![Progress](docs/img/progress.png) |
| **Results** | **Commit detail** |
| ![Results](docs/img/results.png) | ![Detail](docs/img/detail.png) |

## Honest results

Held-out evaluation, pre-registered selection rule (Python, >20k stars, 20–200 MB, not
fork/archived, stars descending, skip already-used repos), full product pipeline on each
repo. Details, validity checks and ablation: [`docs/analysis.md`](docs/analysis.md).

| repo | commits | test prevalence | PR-AUC | random baseline | files-changed baseline | recall@top20 |
|---|---:|---:|---:|---:|---:|---:|
| free-programming-books | 8,630 | 8.7% | 0.238 | 0.087 | 0.188 | 38.7% |
| yt-dlp | 10,000 | 28.7% | 0.360 | 0.287 | 0.349 | 24.4% |
| stable-diffusion-webui | 5,671 | 28.7% | 0.443 | 0.287 | 0.412 | 33.7% |

What that means:

- PR-AUC beats random on 3/3 repos, and beats the files-changed baseline on 3/3 — but
  narrowly on two of them (+3% and +8%).
- Top-20% recall beats the files-changed ranking on only 1/3 repos, and trails it on
  stable-diffusion-webui (33.7% vs 35.0%).
- Ablation: `files_changed` is the only consistent contributor. Under SZZ labels the
  model is effectively a change-size/hotspot ranker. It is useful for triage ordering,
  not for predicting confirmed bugs.

## Quick start

Requires Python 3.14 and Node 22+ (tested versions; CI uses those).

```bash
# backend 
python3 -m venv .venv
.venv/bin/pip install --no-cache-dir -r requirements.txt
.venv/bin/uvicorn faultline.api:app          # http://localhost:8000

# frontend 
cd web
npm ci
npm run dev                                  # http://localhost:5173
```

The first backend start downloads the embedded Postgres binaries and creates `.data/pg`.
Set `FAULTLINE_PGDATA` to use a different directory. Results are re-derivable from the
repo, so the dev profile is disposable.

## API

| Endpoint | Purpose |
|---|---|
| `POST /analyses` | Validate the URL and enqueue an analysis; returns `id` (202, 400, or 429) |
| `GET /analyses/{id}` | Status, stage, metrics |
| `GET /analyses/{id}/commits` | Paged ranked commits (`page`, `sort=risk\|date`, `top_pct`) |
| `GET /analyses/{id}/commits/{sha}` | One commit plus factor contributions and risk band |

One analysis runs at a time (single-slot queue); concurrent POSTs get `429`. Clone has a
300 s timeout and a 500 MB post-hoc cap.

## Development

```bash
.venv/bin/ruff check faultline/ tests/ conftest.py
.venv/bin/python -m pytest -q
cd web && npm run build          # typecheck + production build (~126 kB gzipped JS)
```

CI runs both jobs on every push and pull request: [`.github/workflows/ci.yml`](.github/workflows/ci.yml).
Add the status badge once the GitHub repository exists.

## Limitations

- **File-level SZZ is approximate.** It needs a fix keyword, and the last commit touching
  a file may not be the defect introducer. Line-level blame or issue-linked defects would
  be stronger labels.
- **Right-censoring.** Commits near the history head may not have a fixing commit yet.
- **English keyword bias.** Fix detection uses English subjects.
- **One language, popular repos only.** The evaluation is 3 Python repos with >20k stars;
  it does not establish transfer to other languages or private codebases.
- **One temporal split per repo**, no confidence intervals over alternative splits.
- **Not gate-grade.** Scores order review effort; they are not security verdicts and do
  not justify blocking a merge.


## License

MIT — see [`LICENSE`](LICENSE).

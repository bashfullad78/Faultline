"""Postgres storage: embedded unix socket server, non ORM, per call connections.
shortcut: one embedded server + a fresh connection per call; upgrade = system Postgres +
a pool when a second process or user shows up.
"""
import atexit
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from embedded_postgres import get_server
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from faultline.features import CommitFeatures
from faultline.model import ModelResult

_DATA_DIR = Path(os.environ.get("FAULTLINE_PGDATA", ".data/pg"))
PAGE_SIZE = 50

SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    repo TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT NOT NULL,
    error TEXT,
    metrics JSONB,
    model_params JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS model_params JSONB;
CREATE TABLE IF NOT EXISTS commits (
    analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    sha TEXT NOT NULL,
    author TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    ts TIMESTAMPTZ NOT NULL,
    files_changed INT NOT NULL,
    insertions INT NOT NULL,
    deletions INT NOT NULL,
    max_prior_file_freq INT NOT NULL,
    risk_score DOUBLE PRECISION,
    PRIMARY KEY (analysis_id, sha)
);
CREATE INDEX IF NOT EXISTS commits_scored ON commits (analysis_id, risk_score DESC);
"""

_server = None
_ready = False
_lock = threading.RLock()  # ensure_schema -> _conn both take it


def _conn():
    global _server
    if _server is None:
        with _lock:
            if _server is None:
                _DATA_DIR.parent.mkdir(parents=True, exist_ok=True)
                _server = get_server(_DATA_DIR)  # default stop mode: atexit below shuts it down
                atexit.register(_server.cleanup)
    return psycopg.connect(_server.get_uri(), row_factory=dict_row)


def ensure_schema() -> None:
    global _ready
    if _ready:
        return
    with _lock:
        if _ready:
            return
        with _conn() as conn:
            conn.execute(SCHEMA)
        _ready = True


def create_or_queue(analysis_id: str, repo: str) -> bool:
    """Atomic single-slot queue: insert only if nothing is queued/running (pitfall #7)."""
    ensure_schema()
    with _conn() as conn:
        # serialize check+insert: concurrent POSTs must not both see an empty queue
        conn.execute("SELECT pg_advisory_xact_lock(734021)")
        row = conn.execute(
            """
            INSERT INTO analyses (id, repo, status, stage)
            SELECT %s, %s, 'queued', 'queued'
            WHERE NOT EXISTS (
                SELECT 1 FROM analyses WHERE status IN ('queued', 'running')
            )
            RETURNING id
            """,
            (analysis_id, repo),
        ).fetchone()
    return row is not None


def set_status(analysis_id: str, status: str, stage: str, error: str | None = None) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE analyses SET status = %s, stage = %s, error = %s WHERE id = %s",
            (status, stage, error, analysis_id),
        )


def get_analysis(analysis_id: str) -> dict | None:
    ensure_schema()
    with _conn() as conn:
        return conn.execute(
            "SELECT id, repo, status, stage, error, metrics, created_at FROM analyses WHERE id = %s",
            (analysis_id,),
        ).fetchone()


def save_run(analysis_id: str, features: list[CommitFeatures], result: ModelResult) -> None:
    rows = [
        (
            analysis_id, f.sha, f.author, f.subject,
            datetime.fromtimestamp(f.ts, UTC),
            f.files_changed, f.insertions, f.deletions, f.max_prior_file_freq,
            result.scores.get(f.sha),
        )
        for f in features
    ]
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO commits
                    (analysis_id, sha, author, subject, ts, files_changed,
                     insertions, deletions, max_prior_file_freq, risk_score)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (analysis_id, sha)
                DO UPDATE SET risk_score = EXCLUDED.risk_score
                """,
                rows,
            )
        conn.execute(
            "UPDATE analyses SET metrics = %s, model_params = %s WHERE id = %s",
            (Jsonb(result.metrics), Jsonb(result.params) if result.params else None, analysis_id),
        )


def get_commits(
    analysis_id: str, page: int = 1, sort: str = "risk", top_pct: int | None = None
) -> dict:
    where, params = "analysis_id = %s", [analysis_id]
    if top_pct is not None:
        where += (
            " AND risk_score >= (SELECT percentile_disc(%s) WITHIN GROUP (ORDER BY risk_score)"
            " FROM commits WHERE analysis_id = %s AND risk_score IS NOT NULL)"
        )
        params += [top_pct / 100.0, analysis_id]
    order = "risk_score DESC NULLS LAST, ts DESC" if sort == "risk" else "ts DESC"
    offset = (page - 1) * PAGE_SIZE
    with _conn() as conn:
        total = conn.execute(f"SELECT count(*) AS n FROM commits WHERE {where}", params).fetchone()["n"]
        items = conn.execute(
            f"""SELECT sha, author, subject, ts, files_changed, insertions, deletions,
                       max_prior_file_freq, risk_score
                FROM commits WHERE {where}
                ORDER BY {order} LIMIT {PAGE_SIZE} OFFSET {offset}""",
            params,
        ).fetchall()
    return {"total": total, "page": page, "size": PAGE_SIZE, "items": items}


def get_commit(analysis_id: str, sha: str) -> dict | None:
    with _conn() as conn:
        return conn.execute(
            """
            SELECT c.sha, c.author, c.subject, c.ts, c.files_changed, c.insertions,
                   c.deletions, c.max_prior_file_freq, c.risk_score,
                   a.model_params,
                   (SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY risk_score)
                    FROM commits WHERE analysis_id = c.analysis_id
                    AND risk_score IS NOT NULL) AS p50,
                   (SELECT percentile_disc(0.8) WITHIN GROUP (ORDER BY risk_score)
                    FROM commits WHERE analysis_id = c.analysis_id
                    AND risk_score IS NOT NULL) AS p80
            FROM commits c JOIN analyses a ON a.id = c.analysis_id
            WHERE c.analysis_id = %s AND c.sha = %s
            """,
            (analysis_id, sha),
        ).fetchone()

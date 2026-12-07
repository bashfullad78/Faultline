import asyncio
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from faultline import storage
from faultline.features import extract_features
from faultline.gitclone import CloneError, clone_bare
from faultline.model import FEATURE_NAMES, contributions, train_and_score
from faultline.validation import parse_repo_url

app = FastAPI(title="Faultline")
# dev-only origins: vite serves the UI on :5173, API on :8000
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class AnalysesIn(BaseModel):
    url: str


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/analyses", status_code=202)
async def create_analysis(body: AnalysesIn, background: BackgroundTasks) -> dict:
    try:
        repo = parse_repo_url(body.url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    analysis_id = uuid.uuid4().hex
    ok = await asyncio.to_thread(storage.create_or_queue, analysis_id, repo)
    if not ok:
        raise HTTPException(status_code=429, detail="an analysis is already running")
    background.add_task(run_analysis, analysis_id, repo)
    return {"id": analysis_id, "status": "queued"}


@app.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str) -> dict:
    a = storage.get_analysis(analysis_id)
    if a is None:
        raise HTTPException(status_code=404, detail="unknown analysis")
    return a


@app.get("/analyses/{analysis_id}/commits")
def list_commits(
    analysis_id: str,
    page: int = Query(1, ge=1),
    sort: str = Query("risk", pattern="^(risk|date)$"),
    top_pct: int | None = Query(None, ge=1, le=100),
) -> dict:
    if storage.get_analysis(analysis_id) is None:
        raise HTTPException(status_code=404, detail="unknown analysis")
    return storage.get_commits(analysis_id, page=page, sort=sort, top_pct=top_pct)


@app.get("/analyses/{analysis_id}/commits/{sha}")
def get_commit(analysis_id: str, sha: str) -> dict:
    row = storage.get_commit(analysis_id, sha)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown commit")
    params = row.pop("model_params")
    p50, p80 = row.pop("p50"), row.pop("p80")
    score = row["risk_score"]
    row["risk_band"] = None
    if score is not None and p80 is not None:
        row["risk_band"] = "high" if score >= p80 else "medium" if score >= p50 else "low"
    row["factors"] = (
        contributions(params, {name: row[name] for name in FEATURE_NAMES})
        if score is not None and params else None
    )
    return row


async def run_analysis(analysis_id: str, repo: str) -> None:
    work = Path(tempfile.mkdtemp(prefix="faultline-"))
    try:
        storage.set_status(analysis_id, "running", "cloning")
        await asyncio.to_thread(clone_bare, repo, work / "repo.git")
        storage.set_status(analysis_id, "running", "extracting")
        features = await asyncio.to_thread(extract_features, work / "repo.git")
        storage.set_status(analysis_id, "running", "scoring")
        result = await asyncio.to_thread(train_and_score, features)
        await asyncio.to_thread(storage.save_run, analysis_id, features, result)
        storage.set_status(analysis_id, "done", "done")
    except CloneError as e:
        storage.set_status(analysis_id, "failed", "failed", str(e))
    except Exception as e:  # noqa: BLE001 — untrusted repo input: fail the analysis, never the server
        storage.set_status(analysis_id, "failed", "failed", f"{type(e).__name__}: {e}")
    finally:
        shutil.rmtree(work, ignore_errors=True)

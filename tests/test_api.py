import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient

from faultline import api

client = TestClient(api.app)


def _make_repo(dest: Path) -> None:
    dest.mkdir(parents=True)

    def git(*a: str) -> None:
        subprocess.run(["git", "-C", str(dest), *a], check=True, capture_output=True)

    git("init", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (dest / "a.txt").write_text("x\n")
    git("add", ".")
    git("commit", "-m", "first")


def _wait(aid: str) -> dict:
    for _ in range(200):
        s = client.get(f"/analyses/{aid}").json()
        if s["status"] in ("done", "failed"):
            return s
        time.sleep(0.05)
    raise AssertionError(f"timed out: {s}")


def test_health() -> None:
    assert client.get("/health").json() == {"ok": True}


def test_bad_url_400() -> None:
    assert client.post("/analyses", json={"url": "https://evil.com/o/r"}).status_code == 400


def test_unknown_id_404() -> None:
    assert client.get("/analyses/nope").status_code == 404
    assert client.get("/analyses/nope/commits").status_code == 404
    assert client.get("/analyses/nope/commits/abc").status_code == 404


def test_full_pipeline_extract_score_store(monkeypatch) -> None:
    monkeypatch.setattr(api, "clone_bare", lambda repo, dest: _make_repo(dest))
    r = client.post("/analyses", json={"url": "https://github.com/owner/repo"})
    assert r.status_code == 202
    s = _wait(r.json()["id"])
    assert s["status"] == "done", s
    assert s["metrics"]["status"] == "insufficient_data"  # 1 commit < MIN_TRAIN
    aid = r.json()["id"]
    page = client.get(f"/analyses/{aid}/commits").json()
    assert page["total"] == 1
    sha = page["items"][0]["sha"]
    detail = client.get(f"/analyses/{aid}/commits/{sha}").json()
    assert detail["subject"] == "first" and detail["risk_score"] is None


def test_clone_failure_reported(monkeypatch) -> None:
    def boom(repo, dest):
        raise api.CloneError("git clone failed: nope")

    monkeypatch.setattr(api, "clone_bare", boom)
    aid = client.post("/analyses", json={"url": "https://github.com/owner/repo"}).json()["id"]
    s = _wait(aid)
    assert s["status"] == "failed" and "nope" in s["error"]


def test_extraction_failure_fails_gracefully(monkeypatch) -> None:
    def bad_clone(repo, dest):
        dest.mkdir(parents=True)  # not a git repo → extract raises

    monkeypatch.setattr(api, "clone_bare", bad_clone)
    aid = client.post("/analyses", json={"url": "https://github.com/owner/repo"}).json()["id"]
    s = _wait(aid)
    assert s["status"] == "failed" and s["error"]


def test_detail_includes_factors_and_band(monkeypatch) -> None:
    import math

    from faultline.model import ModelResult

    monkeypatch.setattr(api, "clone_bare", lambda repo, dest: _make_repo(dest))
    # hand-crafted params: logit = -1 + 0.5*log1p(1) + 0.5*log1p(1)
    expected = 1 / (1 + math.exp(-(-1 + math.log(2))))
    params = {"mean": [0.0] * 4, "scale": [1.0] * 4,
              "coef": [0.5, 0.5, 0.0, 0.0], "intercept": -1.0}
    monkeypatch.setattr(
        api, "train_and_score",
        lambda feats: ModelResult(scores={feats[0].sha: expected}, metrics={}, params=params),
    )
    aid = client.post("/analyses", json={"url": "https://github.com/owner/repo"}).json()["id"]
    s = _wait(aid)
    assert s["status"] == "done"
    sha = client.get(f"/analyses/{aid}/commits").json()["items"][0]["sha"]
    detail = client.get(f"/analyses/{aid}/commits/{sha}").json()
    assert math.isclose(detail["risk_score"], expected, rel_tol=1e-9)
    assert detail["risk_band"] == "high"  # only scored commit: p50 = p80 = its score
    logit = params["intercept"] + sum(f["contribution"] for f in detail["factors"])
    assert math.isclose(1 / (1 + math.exp(-logit)), detail["risk_score"], rel_tol=1e-9)
    assert detail["factors"][0]["feature"] in ("files_changed", "insertions")


def test_detail_unscored_has_no_factors(monkeypatch) -> None:
    monkeypatch.setattr(api, "clone_bare", lambda repo, dest: _make_repo(dest))
    aid = client.post("/analyses", json={"url": "https://github.com/owner/repo"}).json()["id"]
    s = _wait(aid)
    assert s["metrics"]["status"] == "insufficient_data"
    sha = client.get(f"/analyses/{aid}/commits").json()["items"][0]["sha"]
    detail = client.get(f"/analyses/{aid}/commits/{sha}").json()
    assert detail["factors"] is None and detail["risk_band"] is None


def test_busy_429() -> None:
    from faultline import storage

    assert storage.create_or_queue("busy-dummy", "github.com/x/y") is True
    try:
        r = client.post("/analyses", json={"url": "https://github.com/owner/repo"})
        assert r.status_code == 429
    finally:
        with storage._conn() as conn:
            conn.execute("DELETE FROM analyses WHERE id = 'busy-dummy'")

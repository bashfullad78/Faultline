from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from faultline import storage
from faultline.features import CommitFeatures
from faultline.model import ModelResult


def _feat(i: int) -> CommitFeatures:
    return CommitFeatures(
        sha=f"s{i}", author="a", ts=1_700_000_000 + i,
        files_changed=1, insertions=1, deletions=0, max_prior_file_freq=0,
        subject="x",
    )


def test_roundtrip() -> None:
    assert storage.create_or_queue("t1", "github.com/o/r") is True
    storage.set_status("t1", "running", "cloning")
    features = [_feat(i) for i in range(5)]
    result = ModelResult(scores={"s3": 0.9, "s4": 0.8, "s2": 0.1},
                         metrics={"status": "ok", "pr_auc": 0.5})
    storage.save_run("t1", features, result)
    a = storage.get_analysis("t1")
    assert a["status"] == "running" and a["metrics"]["pr_auc"] == 0.5
    page = storage.get_commits("t1")
    assert page["total"] == 5
    assert page["items"][0]["sha"] == "s3"  # risk sort, NULLS LAST
    detail = storage.get_commit("t1", "s3")
    assert detail["risk_score"] == 0.9
    assert detail["subject"] == "x"
    assert storage.get_analysis("nope") is None
    storage.set_status("t1", "done", "done")  # clear the single-slot queue


def test_top_pct_filters_to_scored_tail() -> None:
    storage.create_or_queue("t1b", "github.com/o/r")
    storage.save_run("t1b", [_feat(i) for i in range(5)],
                     ModelResult(scores={"s2": 0.1, "s3": 0.8, "s4": 0.9}, metrics={}))
    page = storage.get_commits("t1b", top_pct=50)
    assert page["total"] == 2  # disc(0.5) of [0.1,0.8,0.9] = 0.8
    storage.set_status("t1b", "done", "done")


def test_atomic_single_slot_queue() -> None:
    assert storage.create_or_queue("q1", "github.com/o/r") is True
    assert storage.create_or_queue("q2", "github.com/o/r") is False
    storage.set_status("q1", "done", "done")
    assert storage.create_or_queue("q2", "github.com/o/r") is True
    storage.set_status("q2", "done", "done")


def test_concurrent_enqueue_creates_one_active() -> None:
    with storage._conn() as conn:
        conn.execute("UPDATE analyses SET status = 'done' WHERE status IN ('queued', 'running')")
    ids = [f"race-{i}" for i in range(16)]
    barrier = Barrier(len(ids))

    def attempt(aid: str) -> bool:
        barrier.wait()
        return storage.create_or_queue(aid, "github.com/o/r")

    try:
        with ThreadPoolExecutor(max_workers=len(ids)) as pool:
            results = list(pool.map(attempt, ids))
        assert results.count(True) == 1
    finally:
        with storage._conn() as conn:
            conn.execute("DELETE FROM analyses WHERE id LIKE 'race-%'")

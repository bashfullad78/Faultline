"""Per commit features from a bare repo. Read only, capped, leak safe to avoid temporal leakage)."""
from dataclasses import dataclass
from pathlib import Path

from git import Repo

MAX_COMMITS = 10_000


@dataclass
class CommitFeatures:
    sha: str
    author: str
    ts: int
    files_changed: int
    insertions: int
    deletions: int
    max_prior_file_freq: int
    subject: str = ""
    files: tuple[str, ...] = ()


def extract_features(repo_path: Path, max_commits: int = MAX_COMMITS) -> list[CommitFeatures]:
    """Newest max_commits reachable from HEAD (merges excluded), oldest first walk so
    file frequency features never see the future.

    shortcut: c.stats = one git call per commit (worst case ~minutes at the 10k cap on certain
    machines); upgrade = single `git log --numstat` parse if profiling shows it matters.
    """
    repo = Repo(repo_path)
    newest = []
    for c in repo.iter_commits():
        if len(c.parents) > 1:
            continue
        newest.append(c)
        if len(newest) >= max_commits:
            break
    counts: dict[str, int] = {}
    out: list[CommitFeatures] = []
    for c in reversed(newest):
        files = c.stats.files
        max_prior = max((counts.get(p, 0) for p in files), default=0)
        for p in files:
            counts[p] = counts.get(p, 0) + 1
        out.append(CommitFeatures(
            sha=c.hexsha,
            author=(c.author.name if c.author else None) or "?",
            ts=int(c.committed_date),
            files_changed=len(files),
            insertions=sum(f["insertions"] for f in files.values()),
            deletions=sum(f["deletions"] for f in files.values()),
            max_prior_file_freq=max_prior,
            subject=(c.message or "").strip().split("\n", 1)[0][:200],
            files=tuple(files),
        ))
    return out

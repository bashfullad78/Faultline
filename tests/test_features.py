import subprocess
from pathlib import Path

import pytest

from faultline.features import extract_features


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-b", "main")
    git(r, "config", "user.email", "t@t")
    git(r, "config", "user.name", "t")
    git(r, "config", "commit.gpgsign", "false")
    (r / "a.txt").write_text("one\n")
    git(r, "add", ".")
    git(r, "commit", "-m", "first")
    (r / "a.txt").write_text("one\ntwo\n")
    (r / "b.txt").write_text("bee\n")
    git(r, "add", ".")
    git(r, "commit", "-m", "second")
    return r


def test_features_oldest_first_and_leak_safe(repo: Path) -> None:
    fs = extract_features(repo)
    assert [f.files_changed for f in fs] == [1, 2]
    # a.txt was touched once before the second commit; b.txt never
    assert [f.max_prior_file_freq for f in fs] == [0, 1]
    assert fs[1].insertions == 2 and fs[1].deletions == 0
    assert fs[0].insertions == 1
    assert fs[0].author == "t" and fs[0].ts > 0
    assert fs[0].subject == "first" and fs[1].subject == "second"


def test_merge_commits_excluded(repo: Path) -> None:
    git(repo, "checkout", "-b", "side")
    (repo / "c.txt").write_text("c\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "side")
    git(repo, "checkout", "main")
    (repo / "d.txt").write_text("d\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "main2")
    git(repo, "merge", "--no-ff", "side", "-m", "merge")
    assert len(extract_features(repo)) == 4


def test_cap_keeps_newest(repo: Path) -> None:
    fs = extract_features(repo, max_commits=1)
    assert len(fs) == 1
    assert fs[0].files_changed == 2


def test_works_on_bare_clone(tmp_path: Path, repo: Path) -> None:
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "clone", "--bare", str(repo), str(bare)], check=True, capture_output=True)
    assert len(extract_features(bare)) == 2

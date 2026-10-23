from pathlib import Path

import pytest

from faultline.gitclone import CloneError, clone_bare, clone_cmd, dir_size


def test_clone_cmd_is_hardened() -> None:
    cmd = clone_cmd("github.com/owner/repo", Path("/tmp/x"))
    assert cmd[:2] == ["git", "-c"]
    assert "protocol.file.allow=never" in cmd
    assert "protocol.ext.allow=never" in cmd
    assert "--bare" in cmd and "--filter" not in cmd  # full objects: numstat needs blobs
    # -- separator blocks option injection even if url validation regresses
    assert cmd[cmd.index("--") + 1] == "https://github.com/owner/repo.git"
    assert "--recurse-submodules" not in cmd


def test_dir_size(tmp_path: Path) -> None:
    (tmp_path / "f").write_bytes(b"x" * 1000)
    assert dir_size(tmp_path) == 1000


def test_real_clone(tmp_path: Path) -> None:
    dest = tmp_path / "r.git"
    try:
        clone_bare("github.com/octocat/Hello-World", dest)
    except CloneError as e:
        pytest.skip(f"unavailable here: {e}")
    assert (dest / "HEAD").exists()

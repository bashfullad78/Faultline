"""Hardened bare clone. Bare, full objects: churn features need numstat, and blobless clones turn every diff into
a lazy network fetch (not really useful at, say, 10k commits). Caps bound the disk/time cost instead.
"""
import os
import subprocess
from pathlib import Path

CLONE_TIMEOUT_S = 300
MAX_CLONE_BYTES = 500 * 1024 * 1024

GIT_FLAGS = [
    "-c", "protocol.file.allow=never",
    "-c", "protocol.ext.allow=never",
    "-c", "core.fsmonitor=false",
    "-c", "core.hooksPath=/dev/null",
]


class CloneError(Exception):
    pass


def clone_cmd(repo: str, dest: Path) -> list[str]:
    """argv for a hardened bare clone. repo must already be standard host/owner/repo."""
    return [
        "git", *GIT_FLAGS,
        "clone", "--bare", "--",
        f"https://{repo}.git", str(dest),
    ]


def dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def clone_bare(repo: str, dest: Path) -> None:
    """Clone into dest (must not exist). Raises CloneError on any failure.

    shortcut: size cap is checked after clone (transient spike above cap possible);
    upgrade = pre clone size probe or filesystem quota.
    """
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1", "GIT_TERMINAL_PROMPT": "0"}
    try:
        proc = subprocess.run(
            clone_cmd(repo, dest),
            capture_output=True, text=True, timeout=CLONE_TIMEOUT_S, env=env,
            check=False,  # returncode handled explicitly below
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        raise CloneError(f"clone failed: {e}") from None
    if proc.returncode != 0:
        raise CloneError(f"git clone failed: {proc.stderr.strip()[-300:]}")
    size = dir_size(dest)
    if size > MAX_CLONE_BYTES:
        raise CloneError(f"repo too large: {size} bytes (cap {MAX_CLONE_BYTES})")

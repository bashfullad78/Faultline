"""URL validation"""
import re
from urllib.parse import urlparse

ALLOWED_HOSTS = {"github.com", "gitlab.com", "bitbucket.org"}
REPO_SEG = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


def parse_repo_url(url: str) -> str:
    """Validate a public repo URL to return either standard `host/owner/repo` or raise ValueError.
    DNS/redirect rechecks happen at clone time: this is the cheap gate, not the last one.
    shortcut: exactly owner/repo ie rejects GitLab nested subgroup URLs
    """
    p = urlparse(url)
    if p.scheme != "https":
        raise ValueError("only https URLs are accepted")
    if p.username or p.port:
        raise ValueError("credentials and custom ports are not allowed")
    host = (p.hostname or "").rstrip(".").lower()
    if host not in ALLOWED_HOSTS:
        raise ValueError("host must be one of: " + ", ".join(sorted(ALLOWED_HOSTS)))
    path = p.path.rstrip("/")
    path = path.removesuffix(".git")
    parts = path.strip("/").split("/")
    if len(parts) != 2 or not all(REPO_SEG.fullmatch(s) for s in parts):
        raise ValueError("expected https://host/owner/repo")
    if any(s.startswith(".") for s in parts):
        raise ValueError("expected https://host/owner/repo")
    return f"{host}/{parts[0]}/{parts[1]}"

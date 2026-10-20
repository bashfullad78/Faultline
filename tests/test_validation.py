import pytest

from faultline.validation import parse_repo_url


def test_accepts_and_canonicalizes() -> None:
    assert parse_repo_url("https://github.com/owner/repo") == "github.com/owner/repo"
    assert parse_repo_url("https://github.com/owner/repo.git") == "github.com/owner/repo"
    assert parse_repo_url("https://github.com/owner/repo/") == "github.com/owner/repo"
    assert parse_repo_url("https://GitHub.com/Owner/Repo") == "github.com/Owner/Repo"
    assert parse_repo_url("https://gitlab.com/group/repo") == "gitlab.com/group/repo"
    assert parse_repo_url("https://bitbucket.org/team/repo") == "bitbucket.org/team/repo"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a url",
        "http://github.com/owner/repo",
        "file:///etc/passwd",
        "ssh://git@github.com/owner/repo",
        "https://git@github.com/owner/repo",
        "https://github.com:8443/owner/repo",
        "https://evil.com/owner/repo",
        "https://github.com.evil.com/owner/repo",
        "https://127.0.0.1/owner/repo",
        "https://10.0.0.1/owner/repo",
        "https://github.com/owner",
        "https://github.com/",
        "https://github.com/owner/repo/tree/main",
        "https://github.com/../..",
        "https://github.com/owner/repo%2F..%2F..%2Fetc",
        "https://github.com/.hidden/repo",
    ],
)
def test_rejects(url: str) -> None:
    with pytest.raises(ValueError):
        parse_repo_url(url)

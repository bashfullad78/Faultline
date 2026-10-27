import math

from faultline.features import CommitFeatures
from faultline.model import contributions, label_subject, szz_labels, train_and_score


def _feat(i: int, files: int, subject: str, paths: tuple[str, ...] = ()) -> CommitFeatures:
    return CommitFeatures(
        sha=f"s{i}", author="a", ts=1_700_000_000 + i,
        files_changed=files, insertions=files * 10, deletions=files, max_prior_file_freq=files,
        subject=subject, files=paths,
    )


def _szz_dataset() -> list[CommitFeatures]:
    """Every 6th commit is large and the next commit fixes its file; the rest are small."""
    out: list[CommitFeatures] = []
    for i in range(200):
        if i % 6 == 0:
            out.append(_feat(i, 20, "big change", (f"f{i}",)))
        elif i % 6 == 1:
            out.append(_feat(i, 1, f"fix {i - 1}", (f"f{i - 1}",)))
        else:
            out.append(_feat(i, 1, "tweak", (f"g{i}",)))
    return out


def test_labels() -> None:
    assert label_subject("Fix crash on save") == 1
    assert label_subject("fixed typo") == 1
    assert label_subject("add README") == 0
    assert label_subject("update fixture data") == 0  # no false positive on "fix" prefix


def test_szz_blames_prior_commit_on_fixed_file() -> None:
    features = [
        _feat(0, 1, "add a", ("a.txt",)),
        _feat(1, 1, "fix a", ("a.txt",)),
        _feat(2, 1, "add b", ("b.txt",)),
        _feat(3, 1, "fix b", ("b.txt",)),
        _feat(4, 1, "fix c with no history", ("c.txt",)),
    ]
    assert szz_labels(features) == [1, 0, 1, 0, 0]


def test_synthetic_learnable() -> None:
    features = _szz_dataset()
    r = train_and_score(features)
    assert r.metrics["status"] == "ok"
    assert r.metrics["label_method"] == "file-level-szz"
    assert r.metrics["n_positive"] > 0
    assert r.metrics["pr_auc"] > 0.9
    assert len(r.scores) == 40  # only the newest 20% is ever scored
    assert 0 < r.metrics["defect_recall_top20"] <= 1
    # baselines reported for honest comparison
    assert r.metrics["pr_auc_files_changed_baseline"] > r.metrics["pr_auc_random_baseline"]


def test_insufficient_data_never_fakes_scores() -> None:
    r = train_and_score([_feat(i, 1, "x") for i in range(10)])
    assert r.scores == {} and r.metrics["status"] == "insufficient_data"


def test_no_label_variation() -> None:
    r = train_and_score([_feat(i, 1, "tweak") for i in range(50)])
    assert r.scores == {} and r.metrics["status"] == "no_label_variation_in_train"
    assert r.params is None


def test_contributions_reconstruct_score() -> None:
    features = _szz_dataset()
    r = train_and_score(features)
    assert r.params is not None and r.scores
    for sha, score in list(r.scores.items())[:5]:
        f = next(x for x in features if x.sha == sha)
        raw = {"files_changed": f.files_changed, "insertions": f.insertions,
               "deletions": f.deletions, "max_prior_file_freq": f.max_prior_file_freq}
        logit = r.params["intercept"] + sum(x["contribution"] for x in contributions(r.params, raw))
        assert math.isclose(1 / (1 + math.exp(-logit)), score, rel_tol=1e-9)
    # sorted by absolute influence
    raw = {"files_changed": 5, "insertions": 50, "deletions": 3, "max_prior_file_freq": 2}
    rows = contributions(r.params, raw)
    magnitudes = [abs(x["contribution"]) for x in rows]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert len(rows) == 4 and {x["value"] for x in rows} == {5, 50, 3, 2}

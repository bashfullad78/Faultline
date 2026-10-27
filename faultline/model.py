"""Defect risk model, heuristic labels, temporal split, baselines.
numpy/sklearn are imported inside train_and_score: factor math below is stdlib only.
"""
import math
import re
from dataclasses import dataclass, field

from faultline.features import CommitFeatures

LABEL_RE = re.compile(
    r"\b(fix(?:es|ed|ing)?|bugs?|buggy|patch(?:es|ed)?|hotfix|defects?"
    r"|regress(?:ion|ed)?|crash(?:es|ed)?|errors?)\b",
    re.IGNORECASE,
)
MIN_TRAIN = 30
TEST_FRACTION = 0.2
FEATURE_NAMES = ("files_changed", "insertions", "deletions", "max_prior_file_freq")


@dataclass
class ModelResult:
    scores: dict[str, float] = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)
    params: dict | None = None  # persisted so factors are computable at read time


def label_subject(subject: str) -> int:
    """A fix-keyword commit is evidence for SZZ, not a positive label itself."""
    return 1 if LABEL_RE.search(subject) else 0


def szz_labels(features: list[CommitFeatures]) -> list[int]:
    """File level SZZ: a fix keyword commit marks the previous commit touching each of
    its files as the likely defect introduction. Features are oldest first, so only
    earlier commits can be blamed.

    shortcut: file level SZZ, not line level: a non bug change that touched the file
    last can absorb the blame; upgrade = git blame hunks/issue linked defects.
    """
    last_touch: dict[str, int] = {}
    labels = [0] * len(features)
    for i, f in enumerate(features):
        if label_subject(f.subject):
            for path in f.files:
                prior = last_touch.get(path)
                if prior is not None:
                    labels[prior] = 1
        for path in f.files:
            last_touch[path] = i
    return labels


def contributions(params: dict, raw: dict[str, float]) -> list[dict]:
    """Per feature log odds contributions for one commit; sum + intercept = logit(score).

    raw values are DB scale (counts); training used log1p, so unlog here for scaling.
    """
    rows = [
        {
            "feature": name,
            "value": raw[name],
            "contribution": params["coef"][j] * (math.log1p(raw[name]) - params["mean"][j]) / params["scale"][j],
        }
        for j, name in enumerate(FEATURE_NAMES)
    ]
    rows.sort(key=lambda r: -abs(r["contribution"]))
    return rows


def _xy(features: list[CommitFeatures]):
    import numpy as np

    X = np.log1p(np.array(
        [[f.files_changed, f.insertions, f.deletions, f.max_prior_file_freq] for f in features],
        dtype=float,
    ))
    y = np.array(szz_labels(features), dtype=int)
    return X, y


def train_and_score(features: list[CommitFeatures]) -> ModelResult:
    """Train on the oldest 80%, score only the newest 20%: Requires oldest first input (extract_features order).
    """
    if len(features) < MIN_TRAIN:
        return ModelResult(metrics={"status": "insufficient_data", "n": len(features)})
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    X, y = _xy(features)
    split = int(len(features) * (1 - TEST_FRACTION))
    if y[:split].sum() == 0 or y[:split].sum() == split:
        return ModelResult(metrics={"status": "no_label_variation_in_train", "n": len(features)})
    model = make_pipeline(
        StandardScaler(),
        LogisticRegression(max_iter=1000, class_weight="balanced"),
    )
    model.fit(X[:split], y[:split])
    proba = model.predict_proba(X[split:])[:, 1]
    test_y = y[split:]
    metrics: dict = {
        "status": "ok",
        "n": len(features),
        "n_train": split,
        "n_test": len(test_y),
        "n_positive": int(y.sum()),
        "label_method": "file-level-szz",
        "prevalence": float(test_y.mean()),
    }
    if test_y.sum() > 0:
        k = max(1, int(TEST_FRACTION * len(proba)))
        top_idx = np.argsort(proba)[::-1][:k]
        metrics["pr_auc"] = float(average_precision_score(test_y, proba))
        metrics["pr_auc_random_baseline"] = metrics["prevalence"]
        metrics["pr_auc_files_changed_baseline"] = float(average_precision_score(test_y, X[split:, 0]))
        metrics["defect_recall_top20"] = float(test_y[top_idx].sum() / test_y.sum())
    else:
        metrics["status"] = "no_positives_in_test"
    scaler = model.named_steps["standardscaler"]
    lr = model.named_steps["logisticregression"]
    params = {
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "coef": lr.coef_[0].tolist(),
        "intercept": float(lr.intercept_[0]),
    }
    scores = {features[split + i].sha: float(p) for i, p in enumerate(proba)}
    return ModelResult(scores=scores, metrics=metrics, params=params)

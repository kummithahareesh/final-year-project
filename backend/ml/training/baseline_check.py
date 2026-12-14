"""Sanity baseline (NOT the BiLSTM): hashed char n-grams + linear classifier on normalised URLs.
Shows what F1 the data can support, and exposes dataset shortcuts via cross-source tests.
  python -m ml.training.baseline_check --csv data/urls/urls.csv --out reports/baseline.json
"""

import argparse
import json
from pathlib import Path
import pandas as pd
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.linear_model import SGDClassifier
from ml.models.url_encoding import normalize_url
from ml.training.metrics import pick_threshold, report

vec = HashingVectorizer(
    analyzer="char", ngram_range=(2, 4), n_features=2**18, alternate_sign=False, norm="l2"
)


def X(df):
    return vec.transform(df["url"].map(normalize_url))


def fit_eval(tr, va, tests):
    clf = SGDClassifier(
        loss="log_loss", alpha=1e-6, max_iter=15, tol=None, random_state=42, class_weight="balanced"
    ).fit(X(tr), tr.label)
    t = pick_threshold(va.label.values, clf.predict_proba(X(va))[:, 1])  # validation only
    return {
        n: report(d.label.values, clf.predict_proba(X(d))[:, 1], t) for n, d in tests.items()
    } | {"threshold": t}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    df = pd.read_csv(a.csv)

    def S(split):
        return df[df.split == split]

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    res = {}
    # E1: combined, domain-disjoint; test also broken down by source
    te = S("test")
    res["E1_combined_domain_disjoint"] = fit_eval(
        S("train"),
        S("val"),
        {"test_all": te, **{f"test_{s}": te[te.source == s] for s in te.source.unique()}},
    )
    # E2/E3: train on one source, test on the other (true out-of-distribution check)
    for tr_s, te_s in (("urlphish", "phiusiil"), ("phiusiil", "urlphish")):
        tr = df[(df.source == tr_s) & (df.split == "train")]
        va = df[(df.source == tr_s) & (df.split == "val")]
        res[f"E_train_{tr_s}__test_{te_s}"] = fit_eval(
            tr, va, {f"test_{te_s}(all splits, unseen source)": df[df.source == te_s]}
        )
    # shortcut probe: "has a path" rule on phiusiil test
    ph = te[te.source == "phiusiil"]
    haspath = ph.url.map(
        lambda u: len(normalize_url(u).split("/", 1)) > 1
        and normalize_url(u).split("/", 1)[1] != ""
    ).astype(float)
    res["shortcut_probe_phiusiil_has_path_rule"] = report(ph.label.values, haspath.values, 0.5)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    for k, v in res.items():
        for n, m in v.items() if "probe" not in k else [("rule", v)]:
            if isinstance(m, dict):
                print(
                    f"{k:55s} {n:45s} F1={m['f1']:.4f} P={m['precision']:.3f} R={m['recall']:.3f} n={m['n']}"
                )


if __name__ == "__main__":
    main()

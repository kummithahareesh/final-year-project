"""Decision-level fusion of independent URL and screenshot phishing probabilities.
Weights/threshold are fitted on VALIDATION data of genuinely paired records only."""

from __future__ import annotations
import numpy as np


def _f1(y, p):
    tp = int(((p == 1) & (y == 1)).sum())
    fp = int(((p == 1) & (y == 0)).sum())
    fn = int(((p == 0) & (y == 1)).sum())
    return 0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn)


def fuse(p_url: float | None, p_img: float | None, w_url: float, threshold: float) -> dict:
    """Return a transparent result; never fabricates a missing component."""
    if p_url is None and p_img is None:
        return dict(status="unavailable", probability=None, label=None)
    if p_url is None or p_img is None:
        p = p_url if p_img is None else p_img
        return dict(
            status="partial",
            probability=float(p),
            label=int(p >= threshold),
            note="Only one component model produced a prediction; no fusion applied.",
        )
    p = w_url * p_url + (1 - w_url) * p_img
    return dict(status="fused", probability=float(p), label=int(p >= threshold), w_url=w_url)


def tune(y_val, p_url_val, p_img_val, grid=21) -> dict:
    """Grid-search weight and threshold on validation data only."""
    y = np.asarray(y_val)
    pu = np.asarray(p_url_val)
    pi = np.asarray(p_img_val)
    if not (len(y) == len(pu) == len(pi)) or len(y) < 20 or len(set(y.tolist())) < 2:
        raise ValueError("Need >=20 paired validation samples containing both classes")
    best = (-1.0, 0.5, 0.5)
    for w in np.linspace(0, 1, grid):
        p = w * pu + (1 - w) * pi
        for t in np.linspace(0.05, 0.95, 19):
            f = _f1(y, (p >= t).astype(int))
            if f > best[0]:
                best = (f, float(w), float(t))
    return dict(
        val_f1=best[0], w_url=best[1], threshold=best[2], method="grid-search on validation"
    )

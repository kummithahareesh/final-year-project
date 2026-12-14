import numpy as np
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
    confusion_matrix,
)


def pick_threshold(y, p):
    """Validation-only: threshold maximising F1."""
    best = (0, 0.5)
    for t in np.linspace(0.05, 0.95, 91):
        f = f1_score(y, (p >= t).astype(int), zero_division=0)
        if f > best[0]:
            best = (f, float(t))
    return best[1]


def report(y, p, threshold):
    y = np.asarray(y)
    p = np.asarray(p)
    pred = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return dict(
        n=int(len(y)),
        threshold=float(threshold),
        accuracy=accuracy_score(y, pred),
        precision=precision_score(y, pred, zero_division=0),
        recall=recall_score(y, pred, zero_division=0),
        f1=f1_score(y, pred, zero_division=0),
        roc_auc=float(roc_auc_score(y, p)) if len(set(y.tolist())) == 2 else None,
        confusion_matrix=dict(tn=int(tn), fp=int(fp), fn=int(fn), tp=int(tp)),
        class_distribution=dict(legitimate=int((y == 0).sum()), phishing=int((y == 1).sum())),
    )

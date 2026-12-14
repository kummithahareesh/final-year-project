"""Hybrid (decision-level fusion) evaluation. REQUIRES genuinely paired data: each row is a URL and the
screenshot of that same page, e.g. pairs.csv with columns  url,screenshot,label,split  (split in train/val/test).
Neither Phish-IRIS (no URLs) nor the URL datasets (no screenshots) provide such pairs, so until you collect
paired data this script refuses to run - hybrid performance is then reported as NOT MEASURED.

  python -m ml.training.evaluate_hybrid --pairs pairs.csv --artifacts artifacts
Fusion weight/threshold are tuned on 'val' only; 'test' is scored once.
"""

import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from ml.models.fusion import tune, fuse
from ml.training.metrics import report
from app.services.domains import registered_domain


def evaluate(
    pairs: pd.DataFrame,
    url_fn,
    img_fn,
    out_dir: Path | None = None,
    model_versions: dict | None = None,
    component_thresholds: dict | None = None,
) -> dict:
    need = {"url", "screenshot", "label", "split"}
    if not need <= set(pairs.columns):
        raise ValueError(f"pairs file needs columns {sorted(need)}")
    if pairs["url"].isna().any() or pairs["screenshot"].isna().any():
        raise ValueError("every row must have BOTH a url and a screenshot")
    if not set(pairs["label"].dropna().astype(int).unique()) <= {0, 1}:
        raise ValueError("labels must use 0=legitimate and 1=phishing")
    if not set(pairs["split"].unique()) <= {"train", "val", "test"}:
        raise ValueError("split values must be train, val, or test")
    for s in ("val", "test"):
        if (pairs.split == s).sum() < 20:
            raise ValueError(f"need >=20 paired '{s}' rows; hybrid performance cannot be measured")
        if pairs.loc[pairs.split == s, "label"].nunique() < 2:
            raise ValueError(f"paired '{s}' split must contain both classes")
    val_domains = {registered_domain(u) for u in pairs.loc[pairs.split == "val", "url"]}
    test_domains = {registered_domain(u) for u in pairs.loc[pairs.split == "test", "url"]}
    if val_domains & test_domains:
        raise ValueError("paired validation and test splits share registered domains")
    pu = np.array([url_fn(u) for u in pairs.url])
    pi = np.array([img_fn(s) for s in pairs.screenshot])
    pairs = pairs.assign(p_url=pu, p_img=pi)
    v, t = pairs[pairs.split == "val"], pairs[pairs.split == "test"]
    cfg = tune(v.label.values, v.p_url.values, v.p_img.values)

    def fused(data):
        return np.array(
            [
                fuse(a, b, cfg["w_url"], cfg["threshold"])["probability"]
                for a, b in zip(data.p_url, data.p_img)
            ]
        )

    thresholds = component_thresholds or {"url": 0.5, "screenshot": 0.5}
    res = dict(
        fusion=cfg,
        val=report(v.label.values, fused(v), cfg["threshold"]),
        test=report(t.label.values, fused(t), cfg["threshold"]),
        test_url_only=report(t.label.values, t.p_url.values, thresholds["url"]),
        test_screenshot_only=report(t.label.values, t.p_img.values, thresholds["screenshot"]),
    )
    if out_dir:
        if (
            not model_versions
            or not model_versions.get("url")
            or not model_versions.get("screenshot")
        ):
            raise ValueError("model version IDs are required to version the fusion configuration")
        res["fusion"].update(
            {
                "url_model_id": model_versions["url"],
                "screenshot_model_id": model_versions["screenshot"],
            }
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "fusion.json").write_text(
            json.dumps(
                {
                    "w_url": cfg["w_url"],
                    "threshold": cfg["threshold"],
                    "url_model_id": model_versions["url"],
                    "screenshot_model_id": model_versions["screenshot"],
                },
                indent=2,
            )
        )
        (out_dir / "hybrid_report.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", required=True)
    ap.add_argument("--artifacts", required=True)
    a = ap.parse_args()
    from ml.inference import ModelRegistry

    reg = ModelRegistry(a.artifacts)
    url_manifest = reg._manifest("bilstm")
    screenshot_manifest = reg._manifest("densenet121")
    if not url_manifest or not screenshot_manifest:
        raise SystemExit(
            "Both activated model versions are required before paired fusion evaluation"
        )

    def uf(u):
        r = reg.predict_url(u)
        assert r["status"] == "ok", r
        return r["probability"]

    def imf(p):
        r = reg.predict_screenshot(Path(p).read_bytes())
        assert r["status"] == "ok", r
        return r["probability"]

    report_out = evaluate(
        pd.read_csv(a.pairs),
        uf,
        imf,
        Path(a.artifacts),
        {"url": url_manifest["model_id"], "screenshot": screenshot_manifest["model_id"]},
        {
            "url": float(url_manifest["threshold"]),
            "screenshot": float(screenshot_manifest["threshold"]),
        },
    )
    print(json.dumps(report_out, indent=1))

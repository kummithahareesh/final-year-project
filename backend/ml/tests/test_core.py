import io
import json
import zipfile
import numpy as np
import pytest
from PIL import Image
from ml.models.url_encoding import encode_url, MAX_LEN, VOCAB_SIZE
from ml.models.fusion import fuse, tune
from ml.data.prepare_dataset import safe_extract, label_from_name, build
from ml.training.metrics import report


def test_url_encoding_fixed_len_and_range():
    for u in ["http://a.com", "", "é" * 500, None]:
        e = encode_url(u)
        assert len(e) == MAX_LEN and max(e) < VOCAB_SIZE
    assert encode_url("HTTP://A.com") == encode_url("http://a.com")


def test_label_mapping():
    assert label_from_name("other (3).jpg") == (0, "other", False)
    assert label_from_name("paypal_test (9).png") == (1, "paypal", True)


def test_fusion_never_fabricates():
    assert fuse(None, None, 0.5, 0.5)["status"] == "unavailable"
    r = fuse(0.9, None, 0.5, 0.5)
    assert r["status"] == "partial" and r["probability"] == 0.9
    assert fuse(0.8, 0.4, 0.5, 0.5)["probability"] == pytest.approx(0.6)


def test_fusion_tune_needs_enough_paired_data():
    with pytest.raises(ValueError):
        tune([0, 1], [0.1, 0.9], [0.2, 0.8])
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 100)
    t = tune(y, y * 0.8 + 0.1, y * 0.7 + 0.15)
    assert t["val_f1"] == 1.0


def test_metrics_keys():
    m = report([0, 1, 1, 0], [0.1, 0.9, 0.6, 0.4], 0.5)
    assert m["f1"] == 1.0 and m["confusion_matrix"]["tp"] == 2


def test_safe_extract_blocks_traversal_and_bad_types(tmp_path):
    z = tmp_path / "x.zip"
    buf = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buf, "PNG")
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../evil.png", buf.getvalue())
        zf.writestr("run.py", "print(1)")
        zf.writestr("ok (1).png", buf.getvalue())
    files, skipped = safe_extract(z, tmp_path / "o")
    assert [f.name for f in files] == ["ok (1).png"] and len(skipped) == 2
    assert not (tmp_path / "evil.png").exists()


def test_build_rejects_corrupt_and_splits(tmp_path):
    z = tmp_path / "d.zip"
    with zipfile.ZipFile(z, "w") as zf:
        rng = np.random.default_rng(1)
        for i in range(30):
            b = io.BytesIO()
            Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)).save(b, "PNG")
            zf.writestr(f"{'other' if i % 2 else 'paypal'} ({i}).png", b.getvalue())
        for i in range(6):
            b = io.BytesIO()
            Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)).save(b, "PNG")
            zf.writestr(f"{'other' if i % 2 else 'paypal'}_test ({i}).png", b.getvalue())
        zf.writestr("broken.png", b"notanimage")
    r = build(z, tmp_path / "p", seed=1)
    assert len(r["undecodable_or_bad_dims"]) == 1
    recs = json.loads((tmp_path / "p/manifest.json").read_text())
    names = {s: {x["file"] for x in recs if x["split"] == s} for s in ("train", "val", "test")}
    assert not (names["train"] & names["val"]) and not (names["train"] & names["test"])
    assert all("_test" in n for n in names["test"])


def test_url_normalisation_removes_scheme_and_www():
    from ml.models.url_encoding import normalize_url

    assert normalize_url("HTTPS://www.Example.com/") == "example.com"
    assert normalize_url("http://example.com/a/b?x=1") == "example.com/a/b?x=1"
    assert encode_url("https://www.a.com/x") == encode_url("http://a.com/x")


def test_registry_reports_missing_models_and_unmeasured_fusion(tmp_path):
    from ml.inference import ModelRegistry

    registry = ModelRegistry(tmp_path)
    assert registry.predict_url("https://example.test") == {
        "status": "unavailable",
        "reason": "no active URL model",
    }
    hybrid = registry.predict_hybrid("https://example.test", b"not-an-image")
    assert hybrid["url"]["status"] == "unavailable"
    assert hybrid["screenshot"]["status"] == "unavailable"
    assert hybrid["fusion"]["status"] == "unmeasured"
    assert hybrid["fusion"]["probability"] is None


def test_url_prepare_flips_labels_and_is_domain_disjoint(tmp_path):
    import pandas as pd
    from ml.data.prepare_urls import build

    rows = [(f"https://site{i}.com/p{i}", 1 if i % 3 == 0 else 0) for i in range(300)]
    pd.DataFrame(rows, columns=["url", "label"]).to_csv(
        tmp_path / "a.csv", index=False
    )  # 1 = phishing
    pd.DataFrame([(url, 1 - label) for url, label in rows[:150]], columns=["URL", "label"]).to_csv(
        tmp_path / "b.csv", index=False
    )  # 0 = phishing
    rep = build(
        [f"a:{tmp_path}/a.csv:url:label:1", f"b:{tmp_path}/b.csv:URL:label:0"], tmp_path / "o"
    )
    df = pd.read_csv(tmp_path / "o/urls.csv")
    assert (
        rep["conflicting_urls_dropped"] == 0 and len(df) == 300
    )  # same URL, same meaning after mapping
    assert df[df.url.str.contains("site0.")].label.iloc[0] == 1
    d = {s: set(df[df.split == s].domain) for s in ("train", "val", "test")}
    assert (
        not (d["train"] & d["val"]) and not (d["train"] & d["test"]) and not (d["val"] & d["test"])
    )


def test_hybrid_refuses_without_paired_data_and_works_with_it(tmp_path):
    import pandas as pd
    from ml.training.evaluate_hybrid import evaluate

    little = pd.DataFrame(
        dict(url=["a"] * 5, screenshot=["x"] * 5, label=[0, 1, 0, 1, 0], split=["val"] * 5)
    )
    with pytest.raises(ValueError):
        evaluate(little, lambda u: 0.5, lambda s: 0.5)
    rng = np.random.default_rng(0)
    n = 60
    y = rng.integers(0, 2, n * 2)
    df = pd.DataFrame(
        dict(
            url=[f"https://u{i}.example{i}.com/" for i in range(n * 2)],
            screenshot=[f"s{i}" for i in range(n * 2)],
            label=y,
            split=["val"] * n + ["test"] * n,
        )
    )
    labels_by_url = dict(zip(df.url, df.label))
    labels_by_image = dict(zip(df.screenshot, df.label))
    r = evaluate(
        df,
        lambda u: 0.2 + 0.6 * labels_by_url[u],
        lambda s: 0.3 + 0.4 * labels_by_image[s],
        tmp_path,
        model_versions={"url": "url-test-v1", "screenshot": "image-test-v1"},
    )
    assert r["test"]["f1"] == 1.0 and (tmp_path / "fusion.json").exists()

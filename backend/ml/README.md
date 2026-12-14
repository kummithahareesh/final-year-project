# PhishGuard AI – ML package (drop-in `ml/` folder for your FastAPI backend)

Requires: torch, torchvision, scikit-learn, pillow, pandas (GPU strongly recommended).

## Windows local workflow

Run PowerShell from the `backend` directory. The prepared dataset folders are already under
`data/urls` and `data/phish_iris`; re-run safe preparation only when replacing those inputs.

```powershell
..\.venv\Scripts\python.exe -m pytest ml\tests -q
..\.venv\Scripts\python.exe -m ml.training.baseline_check --csv data\urls\urls.csv --out reports\baseline.json
..\.venv\Scripts\python.exe -m ml.training.train_url --csv data\urls\urls.csv --out artifacts\candidates\bilstm_url_v1 --epochs 15 --batch 256
..\.venv\Scripts\python.exe -m ml.training.train_screenshot --data data\phish_iris --out artifacts\candidates\densenet_screenshot_v1
```

DenseNet121 needs the official ImageNet weights. Set `TORCH_HOME` to a writable local path if the default user cache is not writable, and ensure the environment can reach the official torchvision download host before starting training. Trained checkpoints remain candidates; they are not automatically active.

## Hybrid needs PAIRED data
`data/pairs.csv` with columns `url,screenshot,label,split`. Phish-IRIS has no URLs and the URL sets have no
screenshots, so hybrid is NOT MEASURED until you collect pairs (URL + screenshot of the same page).

## 1. Prepare dataset (safe extract, audit, dedupe, leakage-aware split)
    python -m ml.data.prepare_dataset --zip phish_iris_full.zip --out data/phish_iris --seed 42
Writes `manifest.json` and `audit_report.json`.

## 2. Train DenseNet121 (screenshots)
    python -m ml.training.train_screenshot --data data/phish_iris --out artifacts/candidates/densenet_screenshot_v1

## 3. URLs: merge sources, then train BiLSTM
    python -m ml.data.prepare_urls --out data/urls --src urlphish:Dataset.csv:url:label:1 --src phiusiil:PhiUSIIL.csv:URL:label:0
    python -m ml.training.baseline_check --csv data/urls/urls.csv --out reports/baseline.json   # sanity check, not the BiLSTM
    python -m ml.training.train_url --csv data/urls/urls.csv --out artifacts/candidates/bilstm_url_v1

## 4. Serve
    from ml.inference import ModelRegistry
    registry = ModelRegistry("artifacts")   # only manifests with status="active" are served
New models are saved as status="candidate"; activate only through the existing admin-authorized Model Registry API after reviewing the evaluation report.
Fusion runs only if `artifacts/fusion.json` exists (created by `ml.models.fusion.tune` on PAIRED validation data).

## Tests
    python -m pytest ml/tests

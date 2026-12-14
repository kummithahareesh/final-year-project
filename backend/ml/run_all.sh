#!/usr/bin/env bash
# One-command pipeline. Run from the backend root (the folder that contains ml/).
# Usage: bash ml/run_all.sh  PHISH_IRIS_ZIP  URLPHISH_CSV  PHIUSIIL_CSV
set -euo pipefail
ZIP=${1:?phish-iris zip}; A=${2:?Dataset.csv}; B=${3:?PhiUSIIL csv}
mkdir -p reports artifacts
echo "== 1. unit tests";             python -m pytest ml/tests -q
echo "== 2. prepare screenshots";    python -m ml.data.prepare_dataset --zip "$ZIP" --out data/phish_iris --seed 42
echo "== 3. prepare URLs";           python -m ml.data.prepare_urls --out data/urls --src "urlphish:$A:url:label:1" --src "phiusiil:$B:URL:label:0"
echo "== 4. sanity baseline";        python -m ml.training.baseline_check --csv data/urls/urls.csv --out reports/baseline.json
echo "== 5. train BiLSTM";           python -m ml.training.train_url --csv data/urls/urls.csv --out artifacts/bilstm
echo "== 6. train DenseNet121";      python -m ml.training.train_screenshot --data data/phish_iris --out artifacts/densenet121
echo "== 7. hybrid (needs paired data)"; [ -f data/pairs.csv ] && python -m ml.training.evaluate_hybrid --pairs data/pairs.csv --artifacts artifacts || echo "SKIPPED: no paired url+screenshot data -> hybrid NOT measured"
echo "Reports: reports/ , artifacts/*/manifest.json (status=candidate until an admin activates)"

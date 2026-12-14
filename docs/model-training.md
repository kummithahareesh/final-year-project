# Model training and inference status

## Historical URL XGBoost evaluation

Prior project work trained and activated an XGBoost URL classifier from the supplied `Phishing-Website-Detection-by-Machine-Learning-Techniques-master.zip` reference archive. Its recorded model ID is `3805bbaf-2ae8-422b-89da-50496f2f945d`. However, the corresponding `artifacts/url` model files are absent from this workspace, and MongoDB could not be reached to confirm the registry record. Treat the following as historical evaluation results only; URL inference is unavailable until a model artifact is restored or a new candidate is registered and activated. The model used the application's 14 static URL features and did not visit submitted URLs.

The archive's original pickle model was not loaded. It is an unsafe, incompatible legacy artifact: its code uses 17 features, including page/HTML-derived fields that this application's static-only analyzer cannot produce. Instead, raw labeled URL lists from that archive were cleaned and used to train a new compatible model. The XGBoost JSON artifact and manifest are stored under `artifacts/url`; MongoDB `model_registry`, `model_metrics`, and `training_jobs` contain its registry and evaluation records.

### Dataset preparation and split

- The source archive contains an older benign URL list and a PhishTank feed. The latter was filtered to rows marked verified and online in the supplied snapshot.
- URL strings were validated and normalized for deduplication. Exact duplicate URLs, invalid URLs, and four registered domains appearing in both classes were removed.
- The resulting dataset has 49,276 URLs: 34,548 benign and 14,728 phishing, across 6,316 registered domains (302 benign and 6,014 phishing domains).
- Training, validation, and held-out test groups were separated by registered domain. The validation partition selected the F1 threshold; the test partition was evaluated once by the training job.
- Training selected threshold 0.79 (best iteration 95). The final test partition had 7,715 samples: 4,876 legitimate and 2,839 phishing.

### Measured held-out metrics

| Metric | Result |
| --- | ---: |
| Accuracy | 0.9666 |
| Precision | 0.9875 |
| Recall | 0.9207 |
| F1-score | 0.9530 |
| ROC-AUC | 0.9953 |
| Confusion matrix (actual rows: legitimate, phishing; predicted columns: legitimate, phishing) | `[[4843, 33], [225, 2614]]` |

These are measurements on this historical, source-specific, domain-disjoint test set. They are not expected live-world performance or a guarantee. A smoke check on contemporary familiar domains found a false positive (for example, `google.com` received a high phishing probability). That demonstrates source/time distribution shift and means this model needs additional recent, verified benign domains and external validation before it should be relied on for operational security decisions. Do not interpret its output as proof a website is malicious or safe.

## Train another URL candidate

1. Sign in as an administrator and import a URL CSV in the Training Center. Explicitly map the URL column and labels (`phish` and `benign`); do not infer labels from column order.
2. Approve the validated dataset and select it in a URL XGBoost training job.
3. Start the backend worker (`python -m app.worker`) and submit the job. The HTTP API records the job; training runs in the worker.
4. Inspect the persisted job logs and held-out metrics, then review the candidate. A candidate does not replace the active model automatically.
5. An authorized administrator activates an evaluated candidate in the Model Registry. Existing activation validation checks the feature schema and manifest and writes an audit event.

For repeatable local training, use the archived raw CSVs and the dataset preparation workflow described in `docs/datasets.md`; the cleaned derived CSV is `data/training-source/github-url/url_training_clean.csv`. Do not run source archive scripts or notebooks as part of data preparation.

## Screenshot dataset experiment

The user-supplied `archive (1).zip` was validated and used for DenseNet121 transfer-learning experiments. It contains 1,697 PNGs in explicit `genuine_site_0` and `phishing_site_1` directories. All images decoded and measured 1366x629 or 1366x681. The ZIP has no dataset documentation, provenance, or license statement, so those remain unknown.

Exact-content hashing found 322 duplicate copies. Twenty identical images had conflicting folder labels and were excluded. The resulting set has 1,355 images (952 legitimate, 403 phishing) and 1,064 filename-derived registered-site groups; five groups contain both labels. Train/validation/test were split by site group (871/218/266) with no group overlap. The split is deterministic with seed 42. Training used pretrained timm DenseNet121 ImageNet features, a training-only light-augmentation pass, class-weighted linear/MLP heads, validation-based F1 threshold selection, and early stopping. The visual backbone was frozen because the available machine had no CUDA GPU and full DenseNet fine-tuning was prohibitively slow on CPU.

Six transfer-learning candidates were evaluated on site-disjoint held-out splits. The MobileNetV2 implementation follows the supplied code's pretrained backbone plus global-pooling feature vector, dropout, and sigmoid binary head. TensorFlow's Windows wheel download stalled in this environment, so the requested MobileNetV2 approach was implemented with the project's installed PyTorch/timm stack rather than Keras. Review of timm's pretrained model configuration found the previous MobileNet runs used the wrong normalization; the training and inference code now uses ImageNet channel mean/std normalization and letterboxing. Validation/test augmentation is disabled, and horizontal flipping is omitted because flipped website text is unrealistic.

| Candidate | Architecture/head | Accuracy | Precision | Recall | F1 | ROC-AUC | Validation F1 | Threshold |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `5805382c-a9ad-4236-8bba-404b81c5ec12` | DenseNet121 / linear | 0.5902 | 0.4000 | 0.7595 | 0.5240 | 0.7223 | 0.5532 | 0.20 |
| `ed466581-1a18-43c4-bc88-63d7c2c9d8ad` | DenseNet121 / 256-unit MLP | 0.5414 | 0.3785 | 0.8481 | 0.5234 | 0.7168 | 0.5455 | 0.21 |
| `72699da3-dcd1-4ee0-bc73-f0c8fd9faa30` | MobileNetV2 / frozen encoder + sigmoid head | 0.5902 | 0.3973 | 0.7342 | 0.5156 | 0.6518 | 0.6011 | 0.45 |
| `3a13a925-b0db-4232-92a6-4f286f4c8545` | MobileNetV2 / final-block fine-tune | 0.6264 | 0.4340 | 0.8519 | **0.5750** | 0.7274 | 0.5967 | 0.39 |
| `753a8b9e-5350-47c3-90b6-4515d1f7a7bb` | MobileNetV2 / frozen encoder + corrected ImageNet normalization | 0.6090 | 0.4000 | 0.6329 | 0.4902 | 0.6928 | 0.5839 | 0.47 |
| `aca00516-bd47-4e9b-bed0-cd0dcce58292` | MobileNetV2 / final-block fine-tune + corrected ImageNet normalization | 0.6667 | 0.4468 | 0.5185 | 0.4800 | 0.7244 | 0.6187 | 0.57 |

None reached the requested F1 target (first experiments targeted 0.90; the latest request targeted 0.70). All six model versions are rejected and no screenshot model is active (`/health` reports `screenshot: false`). The two new runs were explicitly rejected in MongoDB, and training code now automatically rejects screenshot checkpoints below 0.70 held-out F1 so they cannot be activated as candidates. This prevents weak predictions from being presented as dependable security results. A direct inference smoke check previously loaded a MobileNetV2 checkpoint successfully and returned a probability for a real screenshot. The best measured held-out F1 remains 0.575, below the target.

The new preprocessing correction did not improve the held-out score on this particular archive. That points to dataset size/content and domain shift as major constraints, not just a model implementation issue. Do not use the higher research-paper scores as a substitute for this project's measurements: the cited MobileNetV2 result (87.6% F1) is on a different MTLP dataset/split, while this local test is domain-separated and contains only 79 phishing screenshots.

The supplied sample is too small and/or insufficiently representative for the requested generalization target with this CPU transfer-learning setup. Do not weaken the site-disjoint split or tune on test results to manufacture a score. Online research resources and a suitable next dataset are documented in `docs/datasets.md`. The abstract's BiLSTM URL branch, Grad-CAM output, and matched hybrid calibration are still not implemented; the existing active URL branch is XGBoost.

To reproduce the screenshot run in PowerShell from the repository root, install the optional pinned ML dependencies and execute the explicit dataset command:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-ml.lock
.\.venv\Scripts\python.exe ml\train_mobilenetv2.py "C:\Users\Hareesh\Downloads\archive (1).zip" --epochs 40 --batch-size 16 --seed 42
```

The script validates the archive, deduplicates and records the dataset under ignored `data/`, performs site-group splits, persists a training job and dataset record in MongoDB, writes an evaluated artifact under `artifacts/candidates/`, and registers its metrics. It never activates the artifact; test F1 under 0.70 is registered as rejected. To fine-tune MobileNetV2's final blocks from a registered artifact, run `ml\finetune_mobilenetv2.py` with `--initial-candidate <model-id>`. A GPU and broader, verified data are recommended for the next experiment.

## Safety and operations

- Never load user-uploaded pickle/joblib or arbitrary serialized model objects. The current XGBoost model is loaded from XGBoost JSON; neural weights must be trusted `state_dict` files.
- Keep candidates separate from active artifacts and activate only after review.
- Record the active model ID and analysis mode with predictions. A probability is a model estimate, not a measured confidence guarantee.
- Acquire recent verified phishing and benign examples, monitor false positives and false negatives, and evaluate time-separated unseen domains before relying on deployment metrics.

## Additional user-provided datasets and ML package (December 2026)

The supplied `phishguard_ml.zip` package was inspected and copied into `backend/ml/` as reference implementation code; its scripts and embedded instructions were not executed. The BiLSTM, DenseNet121, static URL preparation, metrics, and strict paired-fusion workflow are integrated into the backend. Trained artifacts are not shipped by that source archive.

The supplied URL files were mapped explicitly before combining: `Dataset.csv` uses `1=phishing, 0=benign`; the PhiUSIIL file uses `0=phishing, 1=legitimate`. Preparation produced 341,607 records from 352,395 input rows after dropping exact duplicates and 52 cross-label URL conflicts. The fixed-seed split contains 234,104 train, 48,609 validation, and 58,894 test URLs, with zero registered-domain overlap. PhiUSIIL contains a strong source-specific shortcut (bare legitimate domains versus paths in many phishing URLs); scores therefore need cross-source inspection and cannot be generalized to live traffic.

The supplied `Phish-irish.zip` contained 2,849 readable images. Folder labels were explicit: `other` is legitimate (0); brand folders are phishing (1). Preparation removed 400 exact duplicate copies and 129 non-test near-duplicates whose dHash cluster overlapped the official test set. No image failed decoding. Final partitions are train 683, validation 120, and official test 1,517. The archive does not provide URLs, domain IDs, campaign IDs, capture timestamps, or a verified license/provenance record. dHash grouping is only a proxy for related screenshots and does not establish domain-disjoint evaluation.

No honest model metric is reported yet for these newly supplied datasets. The URL BiLSTM one-epoch CPU run did not complete in the available execution window, so no BiLSTM checkpoint or F1 is available. DenseNet121 training is blocked because the ImageNet pretrained checkpoint is not cached and this environment cannot resolve `download.pytorch.org`; the downloaded screenshot dataset alone is insufficient to reproduce transfer learning without those weights. Do not train a random-initialized DenseNet and describe it as pretrained. No matching URL/screenshot pairs were supplied, so hybrid F1/accuracy is **NOT MEASURED** and fusion remains disabled.

Prepared datasets are stored under ignored `backend/data/` and model outputs under ignored `backend/artifacts/`; the original ZIP/CSV files remain untouched. The package tests and selected existing backend tests pass. See the generated `backend/data/urls/url_audit.json` and `backend/data/phish_iris/audit_report.json` for data-quality counts. To resume locally, use the PowerShell commands in the README. For DenseNet, either allow access to the official torchvision checkpoint download or place the verified official DenseNet121 ImageNet weights in the configured Torch cache. For URL training, use a GPU-enabled PyTorch environment or allow the longer CPU job to complete. A trained artifact remains a candidate and requires protected administrator activation.

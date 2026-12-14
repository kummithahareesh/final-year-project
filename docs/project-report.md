# Final-year project report

## Abstract

PhishGuard AI assesses phishing risk from static URL structure and is designed to combine URL and website screenshot signals. The current implementation includes a real-time XGBoost URL classifier trained from a cleaned, historical reference dataset. Screenshot and hybrid models remain planned because no compatible labeled screenshot data or trusted checkpoint is available. Predictions are risk assessments, not guarantees.

## Objectives and scope

- Authenticate users and isolate user data through role-aware backend APIs.
- Extract static URL features without visiting submitted URLs.
- Train, evaluate, version, and activate compatible URL models.
- Provide a UI for analysis, history, and administration.
- Prepare screenshot and decision-level fusion stages for future labeled data.

## Architecture

Describe the Next.js/TypeScript frontend, FastAPI API, MongoDB persistence, isolated training worker, static feature extractor, XGBoost model registry/artifacts, and file storage. Include the system diagram from `architecture.md` and explain that analysis requests do not navigate to submitted URLs.

## Dataset and methodology

The supplied URL archive contributed its benign URL CSV and a PhishTank feed snapshot. Files from the archive were treated as untrusted: scripts/notebooks were not executed and the pickle model was not loaded. The compatible 14-feature model was retrained using this application's static URL parser. After input validation, normalized URL de-duplication, and removal of cross-class registered-domain conflicts, the dataset contained 49,276 samples (34,548 benign, 14,728 phishing) across 6,316 registered domains.

The training worker used registered-domain-disjoint train, validation, and test groups. The validation set selected the classification threshold (0.79); the held-out test partition was 7,715 examples (4,876 benign, 2,839 phishing). The data is historical and highly imbalanced by domain count. Aligned collection dates were unavailable for a valid time split across both classes.

## Implemented model and evaluation

The active URL model is XGBoost JSON, model ID `3805bbaf-2ae8-422b-89da-50496f2f945d`, trained 2026-11-16. Record the following as dataset-specific experimental results, not a live-world guarantee:

| Metric | Held-out result |
| --- | ---: |
| Accuracy | 0.9666 |
| Precision | 0.9875 |
| Recall | 0.9207 |
| F1-score | 0.9530 |
| ROC-AUC | 0.9953 |
| Confusion matrix | `[[4843, 33], [225, 2614]]` |

A manual smoke check showed a high phishing score for `google.com`, a false positive that reveals distribution shift on contemporary, unseen domains. Investigate it and add independently verified recent benign domains before relying on the model. Do not present retrospective test metrics as the quality of an individual prediction.

## Screenshot model, hybrid fusion, and future experiments

The supplied screenshot archive contained 1,697 labeled PNGs but no provenance/license documentation. After exact duplicate removal and removal of 20 conflicting-label duplicate images, 1,355 samples remained (952 legitimate, 403 phishing). A pretrained DenseNet121 image encoder and classifier head were trained with light training-only augmentation. Domain/site group splitting yielded 871 train, 218 validation, and 266 held-out test samples with no group overlap.

Two DenseNet121 and two MobileNetV2 candidates were tested with validation-selected thresholds. The DenseNet linear and MLP heads reached held-out F1 0.5240 and 0.5234. MobileNetV2 with a frozen encoder reached F1 0.5156; fine-tuning its final blocks reached the best measured F1, 0.5750 (accuracy 0.6264, precision 0.4340, recall 0.8519, ROC-AUC 0.7274) on 273 held-out screenshots. None met the requested F1 target of 0.70. The test set is small and the archive provenance is unknown. All screenshot candidates are rejected and inactive; the screenshot API reports the model unavailable rather than presenting weak predictions as dependable. Broader verified data and GPU training remain future work.

The abstract also proposes a BiLSTM URL sequence classifier and decision-level fusion. The current active URL branch is XGBoost, not BiLSTM. No matched URL/screenshot samples are present, so hybrid metrics and Grad-CAM outputs are not claimed. Future work should obtain licensed, current, campaign/domain-tagged screenshots, train the DenseNet on a GPU, reserve a later-time unseen-site test partition, implement the BiLSTM, and tune fusion only on validation data.

## Testing and screenshots

Report only commands that were actually run and the resulting outputs. Add genuine screenshots of the running site and inference UI here; do not use generated sample classifications as measured results. The service health currently reports database connected, URL model available, and screenshot model unavailable.

## Limitations, ethics, and future work

- Historical source data may not represent current phishing or benign traffic; the observed familiar-domain false positive confirms this risk.
- Domain-disjoint splitting reduces direct domain leakage but does not solve temporal, campaign, or source bias.
- Screenshot-only and hybrid inference are unavailable until the visual training data and model are provisioned.
- Results are probabilistic risk assessments, not guarantees. Users should avoid entering credentials into sites they do not independently trust.
- Future work: recent provenance-verified datasets, aligned time-based test sets, screenshot and BiLSTM training, Grad-CAM, matched hybrid calibration, external temporal evaluation, and regular false-positive/false-negative review.

## References

- Supplied GitHub reference archive: `Phishing-Website-Detection-by-Machine-Learning-Techniques-master.zip` (archive hash and preparation details in `datasets.md`).
- PhishTank feed provenance as described by the archive's DataFiles README; the locally supplied data is a historical snapshot, not a current feed.
- XGBoost model/evaluation records in MongoDB `model_registry`, `model_metrics`, and `training_jobs`.

# Local test and model verification report

> Historical sections below describe earlier runs. For the latest workspace check on 2026-12-11, MongoDB was not listening at `127.0.0.1:27017`, and the ignored model-artifact directory did not contain active weights. Therefore the earlier live database/model checks are not evidence of current runtime availability.

## Latest ML package integration checks (2026-12-11)

- The supplied `phishguard_ml.zip` package was inspected and its Python ML modules were added under `backend/ml/` without replacing the separate existing root-level `ml/` directory.
- URL source preparation completed: 341,607 unique/conflict-filtered URL rows, with 234,104 train / 48,609 validation / 58,894 test records and zero registered-domain overlap.
- Screenshot source preparation completed: 2,849 decodable images before deduplication; 400 exact duplicate copies removed and 129 near-duplicates removed from the training/validation pool due to a match with official test clusters. Final split: 683 train / 120 validation / 1,517 test.
- ML unit tests: 11 passed. Selected existing backend URL/dataset/settings tests: 7 passed. Ruff checks passed on the integrated ML package and changed inference/API files.
- The full API integration test run did not complete while MongoDB was unavailable. No new MongoDB model/dataset records could be verified.
- A full URL BiLSTM epoch was started but canceled after several minutes without reaching a progress checkpoint. No trained BiLSTM artifact or new F1 score was produced.
- DenseNet121 training could not start: torchvision's pretrained ImageNet weights were absent from cache, and DNS/network access to `download.pytorch.org` failed. No screenshot model artifact was produced.
- Hybrid metrics are **NOT MEASURED** because the supplied screenshot set has no URL-to-screenshot pair mapping. Fusion remains disabled until genuine matched examples are collected and validated.

## Existing application checks

Environment checked on Windows with Python 3.12.5, Node 22.20, MongoDB Community Server, and Docker Compose v2.

- Backend: 12 pytest tests passed. Authentication coverage includes Argon2id registration at the 7-character boundary, password confirmation, duplicate email rejection, password login and invalid credentials, MongoDB-backed session restoration/logout, mandatory profile completion, forged-role rejection, and user denial from admin APIs. The rest of the suite covers dataset validation, training and model registry behavior, URL features, and settings.
- Backend lint: Ruff check passed.
- Frontend: ESLint and TypeScript checks passed; all 5 Vitest tests passed, covering email sign-in, sign-up success, password mismatch, and invalid credentials. The production build passed with webpack. Next.js 16.4.5's default Turbopack build failed while spawning the CSS worker on this Windows environment; the npm build script now selects webpack explicitly.
- Production dependency audit: `npm audit --omit=dev` reported 0 vulnerabilities. The full development dependency audit still reports 3 moderate findings in the TypeScript ESLint parser's `minimatch` chain; no compatible patched stable parser version was available during this verification.
- Runtime auth smoke checks: `/health` returned `200` with MongoDB connected; local `/login` and `/profile` returned `200`. A synthetic account completed signup, duplicate detection, invalid login, successful login, profile completion, protected history access, admin API denial, logout, and session invalidation through the live HTTP API. The synthetic account was removed after testing.
- MongoDB persistence verification: the configured local server connected to `phishguard_ai`; startup created application collections, including `scan_history`, `model_registry`, `feedback_likes`, and `app_settings`. Existing `phishguard` data was copied non-destructively, and the source database remains intact.

## Model verification in this task

- The supplied URL archive data was cleaned and used to train XGBoost candidate `3805bbaf-2ae8-422b-89da-50496f2f945d`.
- The candidate was activated after admin authorization. The real active URL artifacts are `artifacts/url/model.json` and `artifacts/url/manifest.json`; the model is registered in MongoDB.
- The live `/health` endpoint returned `200`, with MongoDB connected, URL model available, and screenshot model unavailable.
- A direct inference smoke check loaded the active artifact and returned a real probability. Held-out domain-disjoint metrics and dataset caveats are in `docs/model-training.md`.
- The inference smoke check produced a high phishing probability for `google.com`. This is a material false positive on a familiar domain. The historical held-out metrics must not be presented as current or general website performance.
- The supplied screenshot ZIP was validated, deduplicated, split by registered site, and used in two DenseNet121 and four MobileNetV2 training/evaluation runs. After correcting MobileNetV2 preprocessing to match timm's pretrained ImageNet normalization, the new fine-tune run measured held-out F1 0.4800. The best held-out F1 across all six runs remains 0.5750, below the requested 0.70. Every screenshot model is rejected/not active. A checkpoint from the corrected run loaded through the application's inference wrapper and returned a real probability.
- Ruff and Python compilation passed for the changed training/inference files. The backend suite passed: 12 tests. Frontend suite passed: 5 tests; frontend lint and typecheck passed; webpack production build passed.

## Not verified

Live Google sign-in requires user-owned OAuth credentials. The screenshot inference code is verified against a candidate checkpoint, but no screenshot model is active because both measured candidates underperformed. Hybrid inference with two active production models is therefore unavailable. The archive's license/provenance is undocumented. Current temporal testing, automated browser end-to-end flows, retention deletion, production object storage, and Docker image startup were not verified in this model-training task. Do not claim these flows are tested.

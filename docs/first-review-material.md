# PhishGuard AI — First Review Material

**Project title:** PhishGuard AI: Hybrid AI-Based Phishing Website Detection Using URL Analysis and Screenshot Classification  
**Project type:** B.Tech Data Science final-year project  
**Review stage:** First review  
**Team/student details:** Add your name, register number, department, guide, and college before submitting.

> This report separates the proposed design from tested project results. The screenshot model has not met the 0.70 F1 target yet, so it is not active in the application. Do not present the research-paper scores below as PhishGuard AI results.

## 1. Abstract

Phishing websites imitate legitimate online services to trick people into disclosing credentials, financial information, or other sensitive data. Traditional detection that considers only a URL can miss visually deceptive pages, while screenshot-only detection can overlook suspicious URL structure. This project develops PhishGuard AI, a web application for assessing phishing risk through two independent signals: static URL analysis and website-screenshot classification. The proposed image branch uses transfer learning with DenseNet121, and the URL branch is designed around a BiLSTM that learns patterns in URL character sequences. A decision-level fusion stage combines available model probabilities to produce an overall risk assessment. The application is built with Next.js and TypeScript, FastAPI, and MongoDB. Submitted URLs are analyzed as text and are not opened by the application server. The current implementation has a trained XGBoost URL model and screenshot training/inference experiments using MobileNetV2 and DenseNet121. On the supplied screenshot archive, the best site-separated held-out F1 was 0.575, so screenshot predictions and hybrid results are not enabled as active production models. Further work requires a better documented screenshot dataset and additional evaluation before activating the visual model.

## 2. Introduction

Phishing is a social-engineering attack in which a harmful website is presented as a trusted service. Attackers may use deceptive host names, long or unusual URL paths, impersonated logos, and login forms that resemble legitimate pages. A user may not notice these clues when viewing a link or page.

PhishGuard AI is intended to help a user make a more informed decision before interacting with a suspicious website. The user can submit a URL, upload a screenshot, or provide both. URL and screenshot signals are evaluated independently; when compatible models are available, their results can be combined. The output is a risk assessment with contributing indicators, not a guarantee that a site is safe or malicious.

## 3. Problem Statement

Single-signal phishing detectors have limitations. URL rules and URL classifiers may miss deceptive content hosted under unusual or compromised addresses. Visual classifiers may misclassify legitimate login pages or fail to generalize to new site designs. A useful project system should evaluate these signals independently, explain which ones are available, combine them transparently when both are valid, and avoid false claims when a required model is unavailable.

**Problem statement:** Design and evaluate a web-based phishing-risk assessment system that analyzes static URL characteristics and website screenshots, and combines their outputs when validated models are available, while protecting user data and avoiding automatic visits to suspicious URLs.

## 4. Objectives of the Project

1. Build a responsive web application for URL, screenshot, and hybrid phishing-risk assessment.
2. Extract static lexical and structural features from submitted URL strings without visiting them.
3. Train and evaluate a transfer-learning image classifier for phishing versus legitimate website screenshots.
4. Design a decision-level fusion strategy for calibrated URL and screenshot probabilities.
5. Present labels, scores, risk indicators, model versions, and safe-use recommendations clearly.
6. Store accounts, analysis records, dataset metadata, model metadata, and audit events in MongoDB.
7. Provide role-based user and administrator workflows for reviewing datasets and model versions.
8. Evaluate models using precision, recall, F1-score, ROC-AUC, confusion matrix, and leakage-aware data splits.

## 5. Existing System

Common existing approaches include:

- **Blocklists and reputation feeds:** effective for already reported URLs, but may not identify newly created or unreported phishing links.
- **Rule-based URL inspection:** checks URL structure and suspicious tokens; rules may be bypassed by attackers who change URLs.
- **Classical URL machine learning:** learns from hand-engineered lexical and host features; results depend on dataset quality and freshness.
- **Screenshot or visual similarity detection:** looks for visual impersonation, but can confuse similar legitimate and phishing pages and is sensitive to dataset bias.

Research systems such as PhishIntention go beyond plain screenshot classification by examining brand intent and credential-taking intent, including page interaction in an isolated analysis workflow. That is a more complex system than the static image classifier currently tested in this project.

## 6. Proposed System

The proposed PhishGuard AI workflow accepts one or both of a URL and screenshot. The URL analyzer extracts static features and sends them to the URL model. The image analyzer validates and preprocesses the screenshot before inference. If both calibrated models are active, a configured fusion rule combines their probabilities. The result includes each component score, final risk label, indicators, model versions, and timestamp.

The application provides account registration/sign-in, analysis history, feedback, dataset administration, and model-training/registry screens. Privileged actions are authorized by the backend. The main application server does not open submitted URLs. When a model is missing or has failed validation, the system should clearly report that no prediction was generated for that signal.

### Current implementation status

- Web application, FastAPI API, MongoDB persistence, authentication, analysis routes, and training/model-registry workflows exist in the project.
- The URL classifier is an active XGBoost artifact trained against the application's static URL feature schema.
- The abstract's BiLSTM URL branch is a proposed/future model branch; it is not the currently active URL classifier.
- Screenshot training and inference code exists, and several DenseNet121/MobileNetV2 experiments have been run.
- No screenshot classifier is currently active because the best measured held-out screenshot F1 is 0.575, below the project's 0.70 target.
- As a result, hybrid analysis is not yet supported by two qualified active models. Do not claim end-to-end hybrid model results at this review.

## 7. Literature Survey / Related Work

| Work | Main idea | Relevance to this project |
|---|---|---|
| Liu et al., PhishIntention, USENIX Security 2022 | Analyzes webpage appearance to infer brand intent and credential-taking intent; includes a dynamic interaction stage. | Shows why visual appearance alone can produce false positives and why phishing intent requires more than logo matching. The user-submitted URL workflow in PhishGuard remains static and does not reproduce this interaction system. |
| Transfer Learning for Phishing Detection: Screenshot-Based Website Classification, IEEE 2024 | Compares pretrained image networks, including DenseNet, ResNet, EfficientNet, MobileNet, and others on the MTLP screenshot dataset. | Supports transfer learning as an image-classification baseline. Its reported metrics use a different dataset and split and cannot be used as this project's score. |
| Almakhamreh and Bozkir, CrossPhire, Applied Sciences 2026 | Proposes multimodal phishing-page identification using URL, screenshot, and extracted page text, and introduces the Phish360 dataset. | Motivates modality fusion and careful dataset curation. Its multimodal results are not directly comparable to PhishGuard's current screenshot-only experiments. |
| Le et al., URLNet, 2018 | Learns a URL representation directly from character and n-gram patterns using deep learning. | Provides background for the proposed sequence-based URL branch. The deployed project currently uses static engineered features with XGBoost instead. |

The literature reports strong results on its own datasets. Differences in collection dates, class definitions, duplicated pages, train/test partitioning, and domain overlap mean those numbers do not establish the performance of PhishGuard AI.

## 8. System Architecture

```mermaid
flowchart LR
    U[User / Admin] --> FE[Next.js + TypeScript UI]
    FE --> API[FastAPI REST API]
    API --> AUTH[Authentication and role checks]
    API --> URL[Static URL feature extractor]
    URL --> XGB[Active XGBoost URL model]
    API --> IMG[Image validation and preprocessing]
    IMG --> CNN[Candidate screenshot model<br/>currently not active]
    XGB --> FUSE[Decision-level fusion<br/>when both models are qualified]
    CNN --> FUSE
    API --> DB[(MongoDB)]
    API --> STORE[Local/object storage abstraction]
    ADMIN[Authorized ML operator] --> TRAIN[Background training worker]
    TRAIN --> DB
    TRAIN --> STORE
```

**Components:**

- **Presentation layer:** Next.js, React, TypeScript, Tailwind CSS.
- **API layer:** FastAPI routers, Pydantic validation, authorization dependencies, and OpenAPI documentation.
- **Application services:** URL feature extraction, image validation, model inference, report/history, dataset validation, training job orchestration, and moderation.
- **Data layer:** MongoDB collections for users, sessions, analyses, datasets, training jobs, model versions, feedback, and audit logs.
- **Artifact storage:** model checkpoints, dataset files, and reports are stored outside regular MongoDB documents; MongoDB retains metadata and storage references.

## 9. Proposed Methodology

### 9.1 Data preparation

For screenshot datasets, verify labels and provenance, validate image decoding and dimensions, remove exact duplicates, investigate near-duplicates and cross-label conflicts, and retain domain/campaign identifiers where available. Split data by registered domain or campaign so the same website does not appear in both training and test partitions. Keep the test partition separate from threshold selection and model choice.

For URL data, validate URLs, normalize and deduplicate records, map labels explicitly, and remove domains present in conflicting classes. Extract features from the URL string only; do not make network requests in the main application.

### 9.2 URL analysis

The current URL path extracts static lexical features such as URL length, dot/hyphen/digit counts, subdomain indicators, IP-address usage, `@` symbols, suspicious terms, entropy, and other structure signals, then applies the active XGBoost classifier. The proposed abstract branch is a character-level BiLSTM. The currently deployed implementation should be described as XGBoost, not BiLSTM.

### 9.3 Screenshot analysis

The intended model uses ImageNet-pretrained DenseNet121 with a binary classification head. Images are decoded and validated, resized while preserving aspect ratio, padded to a consistent input shape, and normalized using the same preprocessing in training and inference. Fine-tuning should use conservative augmentation, early stopping on validation data, and a checkpoint selected by validation F1. The current MobileNetV2 implementation is an additional transfer-learning experiment based on the supplied training-code idea.

### 9.4 Hybrid decision

After both branches are calibrated on a validation set, compute a weighted probability such as:

`P_hybrid = w_url × P_url + w_image × P_image`, where `w_url + w_image = 1`.

The initial proposed weights are 0.45 for URL and 0.55 for screenshot, but these are starting values only. Tune weights and decision thresholds using validation data; report final metrics once on an untouched test set. If either required model is unavailable, return an honest partial result or a clear unavailable status—never invent a prediction.

### 9.5 Evaluation

Report accuracy, precision, recall, F1-score, ROC-AUC, confusion matrix, class counts, sample count, model version, threshold, and split policy. Inspect false positives and false negatives. Record dataset source, dates, licensing/provenance, and preprocessing version. A high score on one dataset is not a guarantee of live-world detection quality.

## 10. Modules Description

1. **Authentication and roles:** registration, sign-in, session management, logout, and USER/ADMIN permissions.
2. **URL analysis:** validation, static feature extraction, URL-model inference, and risk indicators.
3. **Screenshot analysis:** upload validation, safe image decoding, preprocessing, and visual-model inference when an approved artifact exists.
4. **Hybrid analysis:** component scores and fusion when both qualified models are active.
5. **Dashboard and history:** user's own previous analyses and reports.
6. **Feedback and complaints:** submit and moderate user feedback/report records.
7. **Dataset management:** validate dataset files, labels, previews, and metadata.
8. **Training center:** create and monitor background training jobs with persisted state and logs.
9. **Model registry:** store versions, metrics, candidate/rejected/active state, and support authorized activation/rollback.
10. **Audit and administration:** protected administrative views and records of privileged actions.

## 11. Software Requirements

**Development software:** Windows 10/11, Python 3.12, Node.js 22, npm, MongoDB Community Server, MongoDB Compass, Git, and a modern browser.

**Application stack:** Next.js 16, TypeScript, React, Tailwind CSS, FastAPI, Pydantic, PyMongo, MongoDB, PyTorch, timm, XGBoost, scikit-learn, pandas, NumPy, Pillow, pytest, Vitest, and Playwright where configured.

**Services/configuration:** local MongoDB URI for development; OAuth credentials only when Google sign-in is configured; environment variables in `.env` for local secrets. Never commit passwords, OAuth secrets, or session keys.

## 12. Hardware Requirements

**Minimum development baseline (estimate):** 64-bit Windows PC, 4-core CPU, 8 GB RAM, and enough disk space for the code, datasets, checkpoints, and Node/Python dependencies.

**Recommended for model training (estimate):** 16 GB RAM and an NVIDIA GPU with CUDA support and at least 8 GB VRAM for practical image-model fine-tuning. CPU-only inference and small experiments are possible, but training can be slow. The experiments already run for this project used CPU-only PyTorch; this contributes to long training time and restricts the size of experiments that are practical here.

## 13. Technologies Used

| Technology | Project use |
|---|---|
| Next.js, React, TypeScript | Web frontend and routes |
| Tailwind CSS | Responsive styling |
| FastAPI, Pydantic | REST API and request/response validation |
| MongoDB, PyMongo, Compass | Persistent application data and database inspection |
| XGBoost, scikit-learn | Active URL model and evaluation |
| PyTorch, timm | Screenshot-model experiments and inference wrapper |
| pandas, NumPy, Pillow | Dataset processing and image preprocessing |
| pytest, Vitest | Backend and frontend tests |
| Docker Compose | Local service orchestration configuration |

## 14. Conclusion / Project Progress

PhishGuard AI has a working full-stack foundation, MongoDB-backed application data, authentication and authorization flows, a trained URL model, and a screenshot-model training pipeline. The project has tested screenshot classifiers on a cleaned, site-separated subset of the supplied archive. The best measured screenshot F1 is 0.575, below the target of 0.70; therefore, the visual model remains rejected and inactive. The URL model's held-out F1 is 0.953 on a historical, domain-separated dataset, but its smoke tests revealed false positives, so it also requires broader and more recent validation. The next priority is to obtain a clearly licensed and documented screenshot corpus, train with appropriate hardware, and validate on an untouched domain/campaign-separated test set. Only after both branches pass evaluation should hybrid fusion be calibrated and enabled.

### Current measured results

| Branch | Best project result | Status and caveat |
|---|---:|---|
| URL XGBoost | F1 = 0.9530 | Active artifact; historical dataset and a familiar-domain false positive were observed. Not a real-world guarantee. |
| Screenshot model | F1 = 0.5750 | Below 0.70 target; rejected and not active. |
| Hybrid | No qualified score | Not reported because there is no active qualified screenshot model to fuse with the URL model. |

## 15. References

1. R. Liu, Y. Lin, X. Yang, S. H. Ng, D. M. Divakaran, and J. S. Dong, “Inferring Phishing Intention via Webpage Appearance and Dynamics: A Deep Vision Based Approach,” *USENIX Security Symposium*, 2022. [Paper and presentation](https://www.usenix.org/conference/usenixsecurity22/presentation/liu-ruofan).
2. “Transfer Learning for Phishing Detection: Screenshot-Based Website Classification,” *IEEE Conference Publication*, 2024. [IEEE Xplore](https://ieeexplore.ieee.org/document/10773490/).
3. A. H. A. Almakhamreh and A. S. Bozkir, “CrossPhire: Benefiting Multimodality for Robust Phishing Web Page Identification,” *Applied Sciences*, vol. 16, no. 2, 751, 2026. [Article](https://www.mdpi.com/2076-3417/16/2/751).
4. J. Ma, L. K. Saul, S. Savage, and G. M. Voelker, “URLNet: Learning a URL Representation with Deep Learning for Malicious URL Detection,” 2018. [Paper](https://arxiv.org/abs/1802.03162).
5. Phish360 dataset and documentation. [Project page and academic access instructions](https://web.cs.hacettepe.edu.tr/~selman/phish360-dataset/).


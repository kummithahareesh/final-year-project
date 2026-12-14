# PhishGuard AI

PhishGuard AI is a local-first, MongoDB-backed application with Google OIDC and email/password accounts, static URL feature extraction, screenshot intake, analysis history, feedback with admin moderation, and an administrator training center. Submitted URLs are never visited. Email passwords are stored as Argon2id hashes (legacy scrypt hashes are upgraded at successful login); password-reset email requires SMTP configuration. New registrations always receive the USER role. An explicit one-time command bootstraps the designated administrator and requires changing the initial password at first sign-in. The existing backend supports URL XGBoost and the new BiLSTM/DenseNet121 registry, but no model artifacts were present in this workspace when checked, so real-time analysis will return a transparent unavailable result until a compatible model is trained and activated. Hybrid scoring remains disabled unless calibrated on matched URL and screenshot examples. Newly uploaded datasets are prepared and audited, but do not yet have measured scores. See [the model training notes](docs/model-training.md) and [test report](docs/test-report.md).

## Prerequisites

- Windows 10/11, Python 3.11–3.12, Node.js 22+, npm, MongoDB Community Server, and optionally Docker Desktop.
- MongoDB Compass is an optional GUI client. Confirm the MongoDB Windows service is running before starting the API.
- In Compass, connect using `mongodb://127.0.0.1:27017`; the application database is `phishguard_ai`.
- Google OAuth credentials are optional for local development. Email account registration and sign-in are available; password reset requires the SMTP variables in `.env`. Mock authentication is explicitly development-only.
- Run `python -m app.bootstrap_admin` from the `backend` folder to create `hareesh.kummitha@gmail.com` as an administrator. The command refuses to overwrite an existing account or role. Set `ADMIN_INITIAL_PASSWORD` in the backend environment only; it is stored as an Argon2id hash and must be changed at first sign-in, then complete the required profile.
- Google sign-in requires a Google OAuth web client. Set `GOOGLE_CLIENT_ID` in the backend environment and `NEXT_PUBLIC_GOOGLE_CLIENT_ID` in `frontend/.env.local` to the same web client ID. The server verifies Google's ID token. No Google OAuth credentials are currently configured, so Google sign-in cannot be verified yet.
- Dataset upload and label validation are available within the admin Training Center; `/datasets` redirects there rather than exposing a separate management page.
- Trained model files are not included. See [model training](docs/model-training.md).

## Run on Windows

In PowerShell from this folder:

```powershell
Copy-Item .env.example .env
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.lock
python -m pip install -e backend
python -m uvicorn app.main:app --app-dir backend --reload
```

In a second PowerShell window:

```powershell
Set-Location frontend
npm ci
npm run dev
```

In a third PowerShell window, start the persistent training worker when training is needed:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app.worker
```

Open http://localhost:3000 and http://localhost:8000/docs. MongoDB defaults to `mongodb://127.0.0.1:27017` and database `phishguard_ai`. Configure `.env` before use. Mock authentication is disabled and its endpoint always returns 404. For local Docker, run `docker compose -f infra/docker-compose.yml up --build` (its MongoDB service is isolated from the Windows service). The production configuration requires real secret and OAuth values before it can start; see [deployment](docs/deployment.md).

From the project root, provision the initial administrator without echoing the password or saving it in `.env`:

```powershell
Set-Location backend
$secureInitialPassword = Read-Host "Enter a new administrator setup password" -AsSecureString
$env:ADMIN_INITIAL_PASSWORD = [System.Net.NetworkCredential]::new("", $secureInitialPassword).Password
..\.venv\Scripts\python.exe -m app.bootstrap_admin
Remove-Item Env:ADMIN_INITIAL_PASSWORD
```

The one-time initial password must be at least 7 characters; the first-login flow requires replacing it with a password of at least 12 characters before entering the application. If the email already belongs to a normal account, the command refuses to change it; use its explicit audited migration prompt only after reviewing the account. Then sign in through `/login`, change the setup password, and complete the required profile.

## Inspect application data in MongoDB Compass

1. Start the MongoDB Community Server service.
2. In Compass, connect to `mongodb://127.0.0.1:27017`.
3. Start the API. On first connection it creates `phishguard_ai` and the application collections. The Compass database list may need a refresh.
4. Expand `phishguard_ai`. New successful operations write their records there; restarting the API does not clear them.

Collections include `users`, `sessions`, `scan_history`, `uploaded_files`, `feedback`, `feedback_likes`, `datasets`, `training_jobs`, `model_registry`, `model_metrics`, `audit_logs`, and `app_settings`. Authentication throttling/reset-token collections may also appear when those flows are used. The API stores file metadata and storage references in MongoDB; the file bytes remain under the configured `DATA_DIR` instead of being embedded in MongoDB documents. Startup performs an idempotent, non-destructive copy from the older `phishguard` database when present, mapping `analyses` to `scan_history` and `model_versions` to `model_registry`; the source database is retained.

## Verification

```powershell
python -m pytest backend/tests
Set-Location frontend; npm run lint; npm run typecheck; npm run test; npm run build
```

See [architecture](docs/architecture.md), [security and privacy](docs/security.md), [dataset guide](docs/datasets.md), [model training](docs/model-training.md), [deployment](docs/deployment.md), and [project report outline](docs/project-report.md). API docs are generated by FastAPI at `/docs`.

## Reference archive and current ML limits

The URL reference archive was inspected and its raw labeled URL data was used only after static validation, duplicate/domain-conflict removal, and schema-compatible feature extraction. Its legacy pickle and embedded scripts were not loaded or executed. The newly provided `Dataset.csv`, PhiUSIIL data, and `Phish-irish.zip` are also prepared with explicit label maps and documented split audits. See [dataset provenance](docs/datasets.md) and [model training/evaluation](docs/model-training.md) for details, including current blocked training steps. Historical URL XGBoost test metrics and a false positive on a familiar domain are documented, but the corresponding model artifact is absent from this workspace and those metrics do not represent current live-world accuracy. The DenseNet121 transfer-learning run needs the official pretrained weights, which were not downloadable in the current network-restricted environment. There are no paired samples to validate fusion. Google OIDC requires your OAuth client credentials; see the other documented application limitations in [the test report](docs/test-report.md).

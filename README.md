<div align="center">
  <img src="frontend/public/favicon.svg" width="44" height="44" alt="">
  <h1>PropertyHub</h1>
  <p>Rental operations for property owners, residents, and platform administrators.</p>
  <p>
    <a href="#workspaces">Workspaces</a> &middot;
    <a href="#quick-start">Quick start</a> &middot;
    <a href="#starter-accounts">Starter accounts</a> &middot;
    <a href="#deployment">Deployment</a>
  </p>
  <img src="docs/images/sign-in.png" width="960" alt="PropertyHub desktop sign-in screen with an apartment exterior and an ivory sign-in panel">
</div>

## Workspaces

| Workspace | What you can do |
| --- | --- |
| **Super admin** | Manage organizations and owner accounts, review audit activity, and configure owner logos and branded sign-in links. |
| **Owner** | Manage buildings, units, and tenant records. Issue temporary tenant passwords, generate rent invoices in rupees, review payment claims, and track expenses, maintenance, agreements, and resident documents. Units support floor `0` for ground level. |
| **Tenant** | Sign in through a branded link, replace a temporary password on first sign-in, view invoices and receipts, report payments, upload documents, and submit maintenance requests. Payment claims can be submitted without a transaction or UTR reference. |

The web app uses React, TypeScript, Vite, and Tailwind CSS. FastAPI and MongoDB power the API, with role-based access and organization-scoped records.

## Quick start

These commands use Windows x64 and PowerShell. Install Git, Python 3.11, and Node.js 20.19+ on the 20.x line or 22.12 and later. Start a local MongoDB instance on port `27017`.

### Start the API

```powershell
git clone https://github.com/adhi107/House-Management-system.git
cd House-Management-system\backend

python -m venv env
.\env\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item ..\.env.example .env }

$env:APP_ENV = "development"
$env:MONGODB_URL = "mongodb://localhost:27017"
$env:MONGODB_DATABASE = "propertyhub_dev"
$env:BOOTSTRAP_ACCOUNTS = "true"

.\env\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Start the web app

Open a second terminal at the repository root.

```powershell
cd frontend
npm ci
npm run dev
```

| Service | Local URL |
| --- | --- |
| Web app | `http://localhost:5173` |
| Interactive API reference | `http://127.0.0.1:8000/api/docs` |
| API health | `http://127.0.0.1:8000/api/health` |

Vite proxies local API requests to port `8000`. For a different API origin, set `VITE_API_BASE_URL` in `frontend/.env.local` to the full API base URL, including `/api/v1`.

## Starter accounts

With `BOOTSTRAP_ACCOUNTS=true`, the API creates missing starter accounts on startup. Development and test environments use the following credentials when no bootstrap passwords are configured.

| Role | Sign-in ID | Development password |
| --- | --- | --- |
| Super admin | `superadmin` | `12345` |
| Owner | `owner` | `12345` |
| Tenant | `tenant` | `12345` |

Startup also creates the starter organization and tenant profile. Existing account passwords and property records are preserved. Use the demo seed below when you want to explore the app with sample buildings, units, and invoices.

## Demo data and tests

The demo seed drops and recreates application collections in the configured database. Run it against a disposable local database. It adds a second owner and tenant, `owner2` and `tenant2`, with the same development password.

Run these commands from `backend/` after installing its dependencies.

```powershell
$env:APP_ENV = "test"
$env:MONGODB_URL = "mongodb://localhost:27017"
$env:MONGODB_DATABASE = "propertyhub_test"

.\env\Scripts\python.exe seed.py
.\env\Scripts\python.exe -m pytest -v
```

## Deployment

- Start the API with `APP_ENV=production` and configure MongoDB, `SECRET_KEY`, `JWT_SECRET_KEY`, and comma-separated `CORS_ORIGINS` in the server environment. See [.env.example](.env.example) for the settings template.
- To provision starter accounts on a server, enable `BOOTSTRAP_ACCOUNTS` and set `BOOTSTRAP_SUPERADMIN_PASSWORD`, `BOOTSTRAP_OWNER_PASSWORD`, and `BOOTSTRAP_TENANT_PASSWORD` through the deployment's secret manager. The corresponding `BOOTSTRAP_*_EMAIL` settings configure the contact addresses.
- Run `npm ci` and `npm run build` in `frontend/`, then serve `frontend/dist` over HTTPS with an SPA fallback to `index.html`. Route `/api` and legacy `/uploads` requests to FastAPI when using a shared origin.
- Put `UPLOAD_DIR` and its private sibling directory on persistent storage so tenant documents and payment proofs survive redeployments.

## Source layout

| Path | Contents |
| --- | --- |
| [`backend/app/`](backend/app/) | API routes, database access, permissions, and services |
| [`backend/tests/`](backend/tests/) | API, account provisioning, and organization isolation tests |
| [`frontend/src/`](frontend/src/) | Role-based workspaces, shared UI, and API client |

For changes, open a pull request with a short description and the checks you ran.

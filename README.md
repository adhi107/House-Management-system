<div align="center">
  <img src="frontend/public/favicon.svg" width="44" height="44" alt="">
  <h1>PropertyHub</h1>
  <p>Rental operations for apartments, hostels, PGs, and co-living properties.</p>
  <p>
    <a href="#workspaces">Workspaces</a> &middot;
    <a href="#rental-workflows">Rental workflows</a> &middot;
    <a href="#quick-start">Quick start</a> &middot;
    <a href="#starter-accounts">Starter accounts</a> &middot;
    <a href="#deployment">Deployment</a>
  </p>
  <img src="docs/images/sign-in.png" width="960" alt="PropertyHub sign-in and Book my room options beside an apartment exterior">
</div>

## Workspaces

| Workspace | What you can do |
| --- | --- |
| **Applicant** | Browse public rental inventory, choose a building and move-in date, and request a flat, room, or individual bed. |
| **Owner** | Plan buildings and floors, review bookings, register residents, and manage rent, maintenance, expenses, agreements, and documents. |
| **Tenant** | Sign in through a branded link, change a temporary password on first sign-in, view rent invoices and receipts, report payments, upload documents, and request maintenance. |
| **Super admin** | Manage organizations and owner accounts, review audit activity, and configure owner logos and branded sign-in links. |

The web app uses React, TypeScript, Vite, and Tailwind CSS. FastAPI and MongoDB power the API, with role-based access and organization-scoped records.

## Rental workflows

### Plan a building

Use the **Floor and room planner** when adding a property. Building type sets the starting layouts for apartments, independent homes, villas, commercial spaces, hostels, paying guest (PG) accommodation, and co-living properties. Set the starting floor to `0` for ground level and customize room counts, room numbers, and layouts floor by floor. Floors can be left out of the rental inventory.

Mix whole units, private rooms, and two- to five-sharing rooms. Set rent, security deposit, and monthly maintenance per unit or per bed, with optional price overrides for individual beds. The planner previews the totals before saving. Shared rooms track occupancy and bookings separately for each bed.

### Book a flat, room, or bed

Applicants open **Book my room** from the sign-in page. The selected building determines the sharing choices and address. Owners can set a public booking phone when adding or editing a building. Listings show current and expected availability dates, occupied and open beds, and a breakdown of rent, deposit, and maintenance in rupees.

A request places a 24-hour hold on the selected space and appears on the owner's dashboard and in-app notifications. Accepting extends the hold through at least the requested move-in date. Rejecting releases the space according to its current availability. A hold on a future opening preserves the resident's current assignment.

### Register and assign a tenant

Owners can create a tenant profile on its own or use **Assign now** to select a vacant flat, room, or bed during registration. The assignment records the move-in date, rent due day, and the selected space's charges. Starting from an approved booking links the profile to the held space. Owners can grant portal access and issue a temporary password while the space is occupied. Once they record the move-out, **Assign booked room** in Room bookings assigns the held space to that profile.

Use **Change room** on an assigned tenant’s card or profile to move them now or schedule a future transfer. A scheduled transfer reserves the vacant destination. The current assignment ends on the transfer date when the new assignment starts. Owners can cancel a scheduled transfer to release the destination. Previous invoices and payments stay on the tenant’s history.

### Track move-outs and review documents

Set **Vacate on date** on an occupied space to show the days remaining and expected availability on its card and the owner dashboard. Overdue dates stay flagged until the owner updates or clears the notice or records the move-out. Vacant cards are red and occupied cards are green.

Tenant submissions appear in the owner's **Document Repository**. PDF and image files can be previewed inline. Word files have a text preview. Owners can download the original upload with its filename. Tenant payment claims support optional proof and an optional transaction or UTR reference.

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
| Sign-in | `http://localhost:5173/login` |
| Public booking | `http://localhost:5173/book-room` |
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

Startup creates the starter organization and tenant profile and preserves existing account passwords and property records. Use the demo seed below to explore sample buildings, units, and invoices.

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

The backend suite covers organization isolation, booking holds, floor and bed pricing, assignment during registration, move-out dates, and document access. Run `npm run build` from `frontend/` to check TypeScript and build the web app.

## Deployment

- Start the API with `APP_ENV=production` and configure MongoDB, `SECRET_KEY`, `JWT_SECRET_KEY`, and comma-separated `CORS_ORIGINS` in the server environment. See [.env.example](.env.example) for the settings template.
- To provision starter accounts on a server, enable `BOOTSTRAP_ACCOUNTS` and set `BOOTSTRAP_SUPERADMIN_PASSWORD`, `BOOTSTRAP_OWNER_PASSWORD`, and `BOOTSTRAP_TENANT_PASSWORD` through the deployment's secret manager. The corresponding `BOOTSTRAP_*_EMAIL` settings configure the contact addresses.
- Run `npm ci` and `npm run build` in `frontend/`, then serve `frontend/dist` over HTTPS with an SPA fallback to `index.html`. Route `/api` and legacy `/uploads` requests to FastAPI when using a shared origin.
- Put `UPLOAD_DIR` and its private sibling directory on persistent storage so tenant documents and payment proofs survive redeployments.

## Source layout

| Path | Contents |
| --- | --- |
| [`backend/app/`](backend/app/) | API routes, database access, permissions, and rental services |
| [`backend/tests/`](backend/tests/) | API, account provisioning, rental workflows, and organization isolation tests |
| [`frontend/src/`](frontend/src/) | Applicant booking, role-based workspaces, floor planner, and shared UI components |

For changes, open a pull request with a short description and the checks you ran.

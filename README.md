<div align="center">
  <img src="frontend/public/favicon.svg" width="44" height="44" alt="">
  <h1>PropertyHub</h1>
  <p>Rental operations for apartments, hostels, PGs, and co-living properties.</p>
  <p>
    <a href="#workspaces">Workspaces</a> &middot;
    <a href="#rental-workflows">Rental workflows</a> &middot;
    <a href="#quick-start">Quick start</a> &middot;
    <a href="#starter-accounts">Starter accounts</a> &middot;
    <a href="#deployment">Deployment</a> &middot;
    <a href="#central-whatsapp-automation">WhatsApp automation</a>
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

## Central WhatsApp automation

HousingApp acts strictly as an external business application and API consumer. It schedules notifications, checks organization/property enablement and consent, discovers authorized central events automatically, validates canonical business payloads, and tracks delivery. The Centralized WhatsApp Platform owns templates, template variables, branding, workflow execution, and Meta delivery.

### Setup and rollout

1. **Prepare the backend.** Keep `WHATSAPP_DELIVERY_ENABLED=false` during setup and verification. Configure `WHATSAPP_API_BASE_URL` (defaulting to `https://bot.skillscanjobs.site/api/v1/integrations/`), `WHATSAPP_SYNC_INTERVAL_SECONDS=300` (5-minute registry refresh interval), and a persistent base64-encoded 32-byte `WHATSAPP_MASTER_KEY` in the server secret store. [.env.example](.env.example)
2. **Configure the organization once.** In **Super Admin → Organizations → Create or Edit**, enable **WhatsApp Alerts**, enter the **External Tenant ID** (optional override defaulting to Client Code), enter the **WhatsApp API Key**, and configure rent notification scheduling preferences. No manual event mapping or template variable mapping is required. HousingApp validates credentials against `GET /status`, automatically discovers authorized events via `GET /events?external_tenant_id=...`, resolves canonical contracts, and calculates integration readiness.
3. **Maintain the credential.** Edit displays a masked configured indicator; leave the key blank to preserve it, or enter a replacement to rotate it. Keys are encrypted with AES-256-GCM and a server-side master key; MongoDB stores ciphertext and GET responses/logs never expose plaintext keys.
4. **Organization & property inheritance and consent.** When organization WhatsApp Alerts are ON, existing and newly created properties inherit WhatsApp enablement by default (`whatsapp_preference="inherit"`). Individual properties may opt out (`"disabled"`); properties cannot enable WhatsApp independently when their parent organization is OFF. Existing legacy opt-outs (`whatsapp_enabled=False`) are preserved safely. Manage resident/owner/applicant phone consent in the organization WhatsApp configuration panel.
5. **Dynamic discovery and compatibility.** Events resolve deterministically by canonical identifier (`source_event` / `canonical_event` or matching `event_name` against HousingApp's 16 canonical events). Canonical business fields are sent dynamically according to each discovered event's JSON schema. Incompatible or unavailable events are diagnosed per event without blocking compatible events. An optional **Refresh Events** action is available in Super Admin → WhatsApp Config for troubleshooting.
6. **Enable live delivery only after verification.** `WHATSAPP_DELIVERY_ENABLED` controls actual outbound submission to `POST /events`; integration readiness does not automatically enable live messaging.

Use `status:read`, `events:read`, `events:write` and `requests:read` for base automation; enable `messages:read`, `templates:read` and `usage:read` where needed for diagnostics and tracking. Dedicated inbound lookup credentials are separate from these central scopes.

### HousingApp APIs

All paths below are relative to the HousingApp API prefix `/api/v1`. Super Admin endpoints require a Super Admin session. The delivery history is scoped to the signed-in owner’s organization.

| Method and path | What it does |
|---|---|
| `POST /super-admin/organizations` | Creates the organization, validates & encrypts its WhatsApp API key when enabled, and automatically runs event discovery & contract synchronization. |
| `PUT /super-admin/organizations/{org_id}` | Saves organization settings, reminder preferences, and the WhatsApp switch; triggers event sync automatically on activation or key rotation. |
| `GET /super-admin/organizations` and `GET /super-admin/organizations/{org_id}` | Return organization settings, credential status, and automatic WhatsApp integration readiness summary (`whatsapp_integration_status`, discovered/compatible/incompatible counts, last sync time, live delivery readiness). |
| `POST /properties` and `PUT /properties/{property_id}` | Manage property inheritance (`whatsapp_preference: "inherit" | "disabled"`) and effective `whatsapp_enabled`. Properties default to inheriting org enablement and cannot enable WhatsApp when org alerts are OFF. |
| `GET /super-admin/organizations/{org_id}/whatsapp` | Returns read-only readiness status, discovered `event_registry` with canonical resolution & compatibility diagnostics, scheduling preferences, and lookup/consent configuration. |
| `PUT /super-admin/organizations/{org_id}/whatsapp` | Updates organization rent notification scheduling preferences (plus optional legacy references). Manual event/variable mapping is no longer required. |
| `POST /super-admin/organizations/{org_id}/whatsapp/sync` | Triggers immediate re-discovery and compatibility verification (`.../verify` remains as a backward-compatible alias). |
| `GET /super-admin/organizations/{org_id}/whatsapp/platform/{operation}` | Looks up central `health`, `events`, `templates`, or `usage` for the organization. |
| `PUT /super-admin/organizations/{org_id}/whatsapp/recipients/{role}/{recipient_id}` | Records or revokes recipient eligibility. Use `tenant` with a HousingApp tenant ID, `owner` with a user ID, or `applicant` with a booking ID. Enabling requires the confirmed current phone number. |
| `GET /whatsapp/deliveries` | Lists organization delivery history. Use the optional `property_id` filter for a property. A transfer can appear under its origin or destination. History shows local queue state, central request status, and delivery status, without credentials, phone numbers, or message contents. |

### Central platform APIs

These paths are relative to the backend’s configured WhatsApp base URL. HousingApp sends the organization’s credential in the bearer authorization header. A notification submission also carries the same idempotency key on every retry. Read requests include the external tenant ID to scope the lookup.

| Method and path | How HousingApp uses it |
|---|---|
| `GET /status` | Validates new or replacement keys against the tenant and checks whether WhatsApp is available and configured. |
| `GET /events` | Discovers mapped organization events and checks the published workflows and their expected data fields. |
| `GET /templates` | Discovers templates available to the organization. |
| `GET /usage` | Retrieves organization usage and quota information. |
| `POST /events` | Submits a notification event to the mapped workflow. The request identifies the external tenant, mapped event, normalized recipient phone, and business data. The response supplies a request ID. |
| `GET /requests/{request_id}` | Tracks execution and aggregate delivery for the accepted request. Acceptance means the platform queued the event. Delivery is reported separately. |
| `GET /messages/{message_id}` | Looks up individual message delivery when a message ID is available. Tracks a message ID when the confirmed response supplies one; request aggregate tracking remains available without it. |

Event data identifies the HousingApp organization and, where applicable, the property and unit. Property-scoped events carry the property name and unit label. The central workflow uses this context and the event-specific details to fill its templates.

### Notifications and timing

Set reminder preferences in the Super Admin organization editor. Each rent notification has an enable switch. Scheduled rent reminders default to **9:00 AM IST** and can have their own time overrides. The worker starts with the backend and honors the organization’s schedule across its properties, including when nobody is using the app.

| Rent notification | Default |
|---|---|
| Upcoming | Three days before the due date |
| Due today | On the due date |
| Overdue | Two days after the due date |
| Payment follow-up | Five days after the due date |
| Payment confirmation | Queued immediately after a payment is recorded or a reported payment is approved |

Rent reminders use the current outstanding balance. Partial payments reduce the reminder amount. Full payment or waiver stops reminders. A pending payment claim pauses reminders, and an eligible reminder can resume within the same local day if the claim clears. Missed reminder windows do not send after midnight. Later enabled reminders still run. Manual follow-ups are limited to one per invoice per local day and yield to an enabled automatic reminder due that day.

| HousingApp event | What triggers it and who receives it |
|---|---|
| `rent.reminder.upcoming`, `rent.reminder.due_today`, `rent.reminder.overdue`, `rent.reminder.follow_up` | Scheduled reminders or an owner follow-up through `POST /rent/remind`. The resident receives the invoice number, due date, and outstanding amount. |
| `rent.invoice.updated` | A new invoice through `POST /rent/invoices` or `POST /rent/generate`, or a material revision through `PATCH /rent/invoices/{invoice_id}` to an invoice already communicated by WhatsApp. Bulk generation honors the notify-tenants option. The resident receives the current balance and due date. |
| `rent.payment.confirmed` | A payment recorded through `POST /rent/payments`, or a claim approved through `POST /rent/invoices/{invoice_id}/verify-payment`. The resident receives the receipt number, payment amount, and remaining balance, including after a partial payment. |
| `rent.payment.review_required`, `rent.payment.not_verified` | A payment report through `POST /rent/invoices/{invoice_id}/report-payment` alerts the owner. A rejected claim through `POST /rent/invoices/{invoice_id}/verify-payment` informs the resident of the reason. |
| `booking.action_required`, `booking.status_changed` | A public request through `POST /room-bookings/requests` alerts the owner. A deferred booking that becomes assignable can also alert the owner. Acceptance or release through `PUT /room-bookings/requests/{booking_id}`, and expiry at the stored hold deadline, update the applicant. |
| `occupancy.updated` | Assignment, transfer, planned move-out date changes, or recorded move-out update the resident. These come from the tenant assignment and transfer actions, `PUT /units/{unit_id}/move-out-notice`, and `POST /tenants/{tenant_id}/vacate`. For a cross-property transfer, both property switches must allow delivery. A planned move-out date leaves the assignment active until move-out is recorded. |
| `portal.access_ready` | Initial portal access through `POST /tenants` or `PUT /tenants/{tenant_id}/portal-access`. The message can include a same-registration assignment summary. Passwords stay in the private handoff. |
| `maintenance.review_required`, `maintenance.status_changed` | A resident-created ticket through `POST /maintenance` alerts the owner. A meaningful status change through `PUT /maintenance/{request_id}` updates the resident. |
| `agreement.updated` | Agreement creation through `POST /agreements`, including a separately created successor term, notifies the resident. The expiry reminder goes to the resident and owner 30 days before the agreement ends when no successor already covers the next term. |
| `announcement.published` | An announcement opted into WhatsApp through `POST /announcements`. The existing all-resident, one-property, or one-resident selection determines the audience. |

Business API paths in this table are relative to `/api/v1`.

### Delivery, retries, and tracking

- HousingApp records notification work in a durable MongoDB outbox. Before each submission or retry, it rechecks the organization and applicable property switches, the notification preference, recipient eligibility, the current business record, and the verified central mapping. With live delivery disabled, the worker can queue work without submitting it to the platform.
- Each logical notification keeps one idempotency key across scheduler runs, concurrent workers, application restarts, and retries. Temporary platform failures retry with backoff. Before the first POST, HousingApp encrypts and persists the exact canonical payload using the scoped outbound credential. Unchanged retries replay it with the original key. A changed payload, unreadable snapshot after key rotation, or exhausted ambiguous request is marked for reconciliation, never resubmitted under a new key. Eligibility withdrawal stops further submissions; a previous uncertain attempt remains explicitly flagged.
- Owner payment forms reuse the payment API request key when retrying the same submission. External callers should reuse the `Idempotency-Key` header for the same payment on the same invoice. Claim verification is tied to the original report time. A retry or interrupted receipt write can recover the original receipt and confirmation.
- Owners use **WhatsApp deliveries** (sidebar or More); super admins use the organization detail panel. History separates queue, request, execution, callback and provider delivery outcomes, including uncertainty and expired tracking. Reverification/key rotation does not block status polling for an already accepted request with the same external tenant and a valid current credential. HousingApp checks switches before submission. The supplied guide documents optional central cancellation, but HousingApp does not implement it until its approved contract is available; local disablement cannot recall an accepted message.
- MongoDB stores organization mappings in `whatsapp_integrations`, recipient eligibility in `whatsapp_recipients`, and notification state in `whatsapp_outbox`. Existing environment-backed mappings remain valid. No data backfill is required.

### Files touched

| Area | Repository files |
|---|---|
| Setup and documentation | [README.md](README.md), [.env.example](.env.example) |
| Organization setup, API, and security | [super_admin.py](backend/app/api/routes/super_admin.py), [whatsapp.py](backend/app/api/routes/whatsapp.py), [organization.py](backend/app/schemas/organization.py), [settings.py](backend/app/config/settings.py), [whatsapp_credentials.py](backend/app/services/whatsapp_credentials.py), [main.py](backend/app/main.py), [helpers.py](backend/app/utils/helpers.py) |
| Scheduler, platform client, and tracking | [connection.py](backend/app/database/connection.py), [whatsapp_client.py](backend/app/services/whatsapp_client.py), [whatsapp_delivery.py](backend/app/services/whatsapp_delivery.py), [whatsapp_events.py](backend/app/services/whatsapp_events.py), [whatsapp_payloads.py](backend/app/services/whatsapp_payloads.py) |
| Business event sources and payment retries | [rent.py routes](backend/app/api/routes/rent.py), [rent.py schema](backend/app/schemas/rent.py), [rent_payment_operations.py](backend/app/services/rent_payment_operations.py), [bookings.py](backend/app/api/routes/bookings.py), [tenants.py](backend/app/api/routes/tenants.py), [units.py](backend/app/api/routes/units.py), [maintenance.py](backend/app/api/routes/maintenance.py), [misc.py](backend/app/api/routes/misc.py), [room_transfers.py](backend/app/services/room_transfers.py), [property.py](backend/app/schemas/property.py) |
| Organization, property, announcement, and payment screens | [OrganizationsPage.tsx](frontend/src/pages/superadmin/OrganizationsPage.tsx), [Forms.tsx](frontend/src/pages/owner/Forms.tsx), [EditPropertyModal.tsx](frontend/src/components/properties/EditPropertyModal.tsx), [AnnouncementsPage.tsx](frontend/src/pages/owner/AnnouncementsPage.tsx), [InvoiceDetailModal.tsx](frontend/src/pages/owner/InvoiceDetailModal.tsx), [PaymentSheet.tsx](frontend/src/pages/owner/PaymentSheet.tsx), [PaymentsPage.tsx](frontend/src/pages/owner/PaymentsPage.tsx), [client.ts](frontend/src/api/client.ts), [types/index.ts](frontend/src/types/index.ts) |
| Tests | [test_whatsapp.py](backend/tests/test_whatsapp.py), [test_whatsapp_credentials.py](backend/tests/test_whatsapp_credentials.py) |

### Verification status

The earlier credential rollout recorded deployment checks, but they do not certify these completion changes. Current implementation results, actual lookup API documentation, all 16 contracts, central configuration requirements and an end-to-end checklist are maintained in [docs/WHATSAPP_INTEGRATION.md](docs/WHATSAPP_INTEGRATION.md). Machine-readable local contracts are in [docs/whatsapp-event-contracts.json](docs/whatsapp-event-contracts.json). Live delivery remains disabled until explicit authorization; mocked tests and a successful build do not establish production readiness.


### Secured business lookups for central workflows

The organization detail panel manages a separate, revocable 1–90 day lookup credential (UI rotation defaults to 30 days), public contact source and explicitly verified payment instructions. Lookup credentials are returned once and stored only as a SHA-256 hash; they are not the outbound integration key or a user JWT. Both implemented GETs require the assigned external tenant, original accepted request ID and original recipient header, and enforce current consent, organization/property gates and entity ownership:

- `GET /api/v1/whatsapp/business/invoices/{invoice_id}` — current fee details, invoice and resident outstanding balances, approved configured administrator contact, and verified instructions only when configured.
- `GET /api/v1/whatsapp/business/payments/{payment_id}` — actual recorded receipt details bound to the original payment confirmation. No fabricated PDF/receipt URL or payment link is returned.

Authentication, exact parameters, response fields, key management and central HTTP-node examples: [business API guide](docs/WHATSAPP_INTEGRATION.md#business-lookup-api). Service reads remain separate from central conversation/button routing. Never enable overlapping central rent schedules or add direct Meta integration to HousingApp.

When changing event fields, update `whatsapp_contracts.py`, the generated contract catalog, integration tests and this README’s linked guide together. Re-discover and verify affected central mappings before enabling new dispatch. Keep the assessment/configuration documents as historical review artifacts; the implementation guide describes current behavior.

Current validation: **109 backend tests passed** (covering all core business modules, dynamic canonical event discovery, schema-aware payload validation, organization/property inheritance, cross-org isolation, idempotent retries, and legacy migration) plus the frontend production build (`tsc && vite build`). No live central/provider test or browser-driven UI smoke test was performed. See [docs/WHATSAPP_INTEGRATION.md](docs/WHATSAPP_INTEGRATION.md) for test isolation details, central API contract notes, and end-to-end verification steps.

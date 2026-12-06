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

HousingApp schedules notifications, checks whether they can be sent, and tracks delivery. The central WhatsApp platform owns templates, branding, workflow execution, and button handling. All properties in an organization share one central tenant, one set of event mappings, and one credential. Individual properties keep their own WhatsApp alerts switch.

### Setup and rollout

1. **Prepare the backend.** Keep `WHATSAPP_DELIVERY_ENABLED=false` during setup. The central base URL is configured through `WHATSAPP_API_BASE_URL` and defaults to `https://bot.skillscanjobs.site/api/v1/integrations/`. Provision a persistent, base64-encoded 32-byte `WHATSAPP_MASTER_KEY` through the server secret store. Keep that key across deployments so the server can decrypt existing credentials. [.env.example](.env.example)
2. **Configure the organization.** In **Super Admin → Organizations → Create or Edit → Platform entitlements**, select **WhatsApp Alerts**. Enter the organization’s central **WhatsApp API Key** if it has no configured key. For keys entered in these forms, the saved **Client Code** is the central external tenant ID. HousingApp checks the key and Client Code through the central status API before saving or enabling alerts. An invalid key, tenant mismatch, or unavailable central status check prevents activation.
3. **Maintain the credential.** Edit displays a masked configured indicator. Leave the field blank to keep the current key, or enter a replacement to rotate it. HousingApp validates a replacement before replacing the saved key. Unchecking **WhatsApp Alerts** hides the key and timing controls and preserves the saved key and reminder settings. Keys entered in the forms are encrypted with AES-256-GCM and the server-side master key. MongoDB stores ciphertext. GET responses and logs do not include the plaintext key. Existing environment-backed mappings continue to use their existing external IDs and `WHATSAPP_CREDENTIAL_<NAME>` references.
4. **Configure properties and recipients.** Enable **WhatsApp alerts** on each participating property. Existing properties without the setting start disabled. Register recipient consent against the current phone number using the recipient API below. A phone number change requires confirming eligibility again. Owners use **Also queue for WhatsApp when delivery is enabled** to opt a particular announcement into WhatsApp.
5. **Map and verify central workflows.** Discover the organization’s central events and templates, then map HousingApp events to the appropriate central workflows. Verify tenant health, pinned events, and expected data fields with the verification API below. Review message wording, variables, and buttons on the central platform. Updating mappings or replacing a key resets full delivery verification. The form’s status check confirms access to the tenant, and the verification API checks workflow readiness.
6. **Enable live delivery after end-to-end verification.** Confirm the rent cadence with the central team and turn off overlapping central timers. Enable `WHATSAPP_DELIVERY_ENABLED` only after a real organization key, workflows, and intended recipients have been verified. The credential rollout was deployed with live delivery disabled.

The central key needs `status:read`, `events:read`, `events:write`, `requests:read`, `messages:read`, `templates:read`, and `usage:read` for the operations below.

### HousingApp APIs

All paths below are relative to the HousingApp API prefix `/api/v1`. Super Admin endpoints require a Super Admin session. The delivery history is scoped to the signed-in owner’s organization.

| Method and path | What it does |
|---|---|
| `POST /super-admin/organizations` | Creates the organization and saves its validated key if WhatsApp is enabled. Uses the Client Code as the external tenant ID for the new credential. |
| `PUT /super-admin/organizations/{org_id}` | Saves organization settings, reminder preferences, and the WhatsApp switch. Accepts an optional replacement key. |
| `GET /super-admin/organizations` and `GET /super-admin/organizations/{org_id}` | Return organization settings and whether a key is configured. |
| `POST /properties` and `PUT /properties/{property_id}` | Save the property’s WhatsApp alerts switch. The property uses the parent organization’s configuration. |
| `GET /super-admin/organizations/{org_id}/whatsapp` | Shows the external tenant ID, event mappings, and verification state. |
| `PUT /super-admin/organizations/{org_id}/whatsapp` | Saves HousingApp-to-central event mappings. For an encrypted credential, supply only the event mappings and manage the key in the organization editor. The existing external ID and environment reference options remain available for legacy mappings. |
| `POST /super-admin/organizations/{org_id}/whatsapp/verify` | Checks central tenant health, verifies mapped events and their supported data fields, and records the verification result. |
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
| `GET /messages/{message_id}` | Looks up individual message delivery when a message ID is available. The current event and request responses do not list individual message IDs. |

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
| `agreement.updated` | Creation or renewal through `POST /agreements` notifies the resident. The expiry reminder goes to the resident and owner 30 days before the agreement ends when no successor already covers the next term. |
| `announcement.published` | An announcement opted into WhatsApp through `POST /announcements`. The existing all-resident, one-property, or one-resident selection determines the audience. |

Business API paths in this table are relative to `/api/v1`.

### Delivery, retries, and tracking

- HousingApp records notification work in a durable MongoDB outbox. Before each submission or retry, it rechecks the organization and applicable property switches, the notification preference, recipient eligibility, the current business record, and the verified central mapping. With live delivery disabled, the worker can queue work without submitting it to the platform.
- Each logical notification keeps one idempotency key across scheduler runs, concurrent workers, application restarts, and retries. Temporary platform failures retry with backoff. Stale or ineligible work is suppressed, and a changed message is kept out of a retry under an already-used key.
- Owner payment forms reuse the payment API request key when retrying the same submission. External callers should reuse the `Idempotency-Key` header for the same payment on the same invoice. Claim verification is tied to the original report time. A retry or interrupted receipt write can recover the original receipt and confirmation.
- Owners can check whether an item is queued, accepted, retrying, failed, or suppressed through delivery history. Central execution and delivery statuses are tracked separately. HousingApp checks its switches before submitting. Once the central platform accepts a request, its API provides no per-request cancellation or live property-switch check.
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

### Verification at deployment

The credential rollout passed 61 backend tests, the frontend production build, and the deployed HTTPS frontend and API health checks. The tests covered organization isolation, scheduling, partial payments, duplicate prevention, retries, key rotation, invalid keys, tenant mismatch, and enable/disable behavior. No live WhatsApp messages were sent during deployment.

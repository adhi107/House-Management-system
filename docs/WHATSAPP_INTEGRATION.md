# HousingApp centralized WhatsApp integration

Dynamic configuration-driven refactoring · 17 December 2026. This describes the current refactored codebase, eliminating manual event mapping, manual template variable mapping, AI mapping heuristics, and manual verification gates. No central source code, deployed credentials or live notification settings were changed. **Live WhatsApp delivery stays disabled until explicit authorization.** No production-readiness claim follows from mocked tests.

## Architecture: Configure once, discover dynamically, execute automatically

HousingApp remains strictly an external API consumer of `/api/v1/integrations`. Super Admins only configure organization enablement, external tenant ID, encrypted WhatsApp API key, and scheduling preferences.

- **Automatic discovery & sync (`whatsapp_credentials.py`)**: Syncs automatically on organization creation/activation, credential rotation, backend startup, periodic 5-minute refresh (`WHATSAPP_SYNC_INTERVAL_SECONDS=300`), and stale/authorization error detection. Uses concurrency-safe MongoDB leases and per-credential versioning.
- **Deterministic canonical resolution (`whatsapp_contracts.py`)**: Resolves central `GET /events` entries strictly via authoritative canonical identifier fields (`canonical_event`, `source_event`, `source_event_name`, `canonical_event_name`) or exact `event_name` match against HousingApp's 16 local contracts (`EVENT_FIELDS`). Ambiguous collisions and unrecognized events are rejected cleanly without fuzzy/AI guessing.
- **Schema-aware canonical payload preparation (`whatsapp_payloads.py`, `whatsapp_contracts.py`)**: Projects canonical business data to match the discovered schema (`additionalProperties: false` support, required-field guarantee checks, optional null/omission handling, `planned_vacate_date: null` preservation) without template/workflow coupling or fabricating values.
- **Organization & property inheritance (`whatsapp_events.py`, `properties.py`)**: Uses `whatsapp_preference: "inherit" | "disabled"`. Org OFF blocks all properties; new properties inherit org settings; existing legacy `whatsapp_enabled=False` opt-outs stay preserved (`whatsapp_legacy_ambiguous=True`).
- **Backward-compatible migration (`migrate_legacy_whatsapp_integrations`)**: Preserves encrypted/env credentials, consent records, notification preferences, outbox history, idempotency keys, and `legacy_events`. Integrations whose legacy names lack canonical identifiers enter `migration_status="manual_review_required"` cleanly without resending historical outbox records.

## Existing functionality reused

Existing business routes persist intents; `whatsapp_events.py` drains them into the unique outbox; `whatsapp_delivery.py` rechecks eligibility, validates canonical payloads against the synced registry, and dispatches through `whatsapp_client.py`. Existing AES-256-GCM encrypted credentials, legacy environment references, rent schedules, receipt/payment recovery, consent matching, lookup APIs, and request/message tracking remain in use. No new business event producer, template designer, workflow engine, button router, or direct Meta client was introduced.

## Missing functionality completed

- Super Admin → Organizations → organization detail now includes assigned external tenant ID/key configuration, alert enablement, discovery, all 16 local contracts, mapping editor, verification, searchable recipient consent controls, lookup-key management, verified business settings and delivery history.
- Owners have **WhatsApp deliveries** in the sidebar and More menu, with property filter, pagination, queue/request/execution/delivery metadata and uncertainty/failure information. Existing property settings and announcement opt-in remain unchanged.
- Organization create/update accepts `whatsapp_external_tenant_id` independently of Client Code. Existing mappings retain their assigned ID on key rotation unless explicitly changed. Changing ID requires re-entering and validating the key. Original forms without this field retain backward compatibility.
- Two dedicated read-only business APIs implement current fee/balance/receipt/contact/payment-instruction projections. Lookup credentials are separate, scoped, expiring and revocable. No generated payee, payment link or downloadable receipt URL exists.
- Verification saves discovered schemas. Dispatch validates actual data against the local contract and saved central schema, including formats, enum/bounds and required fields. Remote schema references are rejected to prevent network retrieval. Full local contracts are published in [whatsapp-event-contracts.json](whatsapp-event-contracts.json).
- Optional absent fields are omitted instead of emitted as null. `planned_vacate_date:null` remains intentional for a cleared move-out plan. Central contracts must allow that variant.

## Configuration and administration APIs

Paths in this section are relative to `/api/v1`. Administrative routes require a Super Admin user JWT, not a lookup credential. No table entry implies it has been called against the live central tenant.

| Method/path | Request / response |
|---|---|
| `POST /super-admin/organizations` | Existing create body; optional `whatsapp_external_tenant_id` (1–100 characters) and write-only `whatsapp_api_key`, alongside enabled alerts. Uses Client Code only as a backward-compatible default. |
| `PUT /super-admin/organizations/{org_id}` | Existing settings/key update; accepts separately assigned external ID. Disabling preserves credentials and schedules. Changing ID requires key re-entry. |
| `GET /super-admin/organizations/{org_id}/whatsapp` | `{success,data:{external_tenant_id,event_registry,integration_status,...},readiness,organization,global_delivery_enabled,live_delivery_ready,rent_notifications,local_events}`. Read-only readiness & compatibility overview; no key/hash/ciphertext returned. |
| `PUT /super-admin/organizations/{org_id}/whatsapp` | Updates organization rent notification scheduling preferences (plus optional legacy credential ref). Manual event/variable mapping is no longer required. |
| `GET /super-admin/organizations/{org_id}/whatsapp/platform/{operation}` | Server-authenticated proxy (`health`, `events`, `templates`, `usage`) scoped to the assigned external tenant, plus deterministic compatibility analysis for `events`. |
| `POST /super-admin/organizations/{org_id}/whatsapp/sync` | Forces immediate tenant-scoped event discovery, canonical contract compatibility check, and readiness recomputation (`.../verify` remains as a compatibility alias). |
| `GET /super-admin/organizations/{org_id}/whatsapp/recipients` | Query `role=tenant|owner|applicant`, `search` (name, literal escaped matching), `page` (50 per page). `{data:[{id,full_name,phone,enabled,updated_at,consent_source,consent_reference}],has_next}`. Current-phone matching determines enabled state. |
| `PUT /super-admin/organizations/{org_id}/whatsapp/recipients/{role}/{recipient_id}` | `{enabled,phone,consent_source?,consent_reference?}`. Enabling requires matching current normalized phone. Records actor/time and bounded last-100 change history. UI requires evidence for enablement; optional API evidence preserves older callers. |
| `GET /super-admin/organizations/{org_id}/whatsapp/deliveries` | Query `property_id?`, `page=1`, `limit=50` (max 100). Same sanitized history as owner route, scoped to selected organization. |
| `GET /whatsapp/deliveries` | Owner JWT; owner organization only. Same filters. Transfer rows can match origin/destination property. |
| `POST /super-admin/organizations/{org_id}/whatsapp/lookup-key` | `{days:30}`; range 1–90. Returns `{success:true,key,expires_at}` once, with `Cache-Control:no-store`. Rotates immediately; only SHA-256 hash/expiry/actor/time stored. Requires existing integration. |
| `DELETE /super-admin/organizations/{org_id}/whatsapp/lookup-key` | Immediate revocation; `{success:true}`. |
| `GET /super-admin/organizations/{org_id}/whatsapp/business-settings` | `{success,data,lookup_key_configured,lookup_key_expires_at}`; never returns lookup key/hash. |
| `PUT /super-admin/organizations/{org_id}/whatsapp/business-settings` | Body below; records update actor/time and payment verification time. No messaging/API routing configuration is stored here. |

Business settings body:

```json
{
  "public_contact_source": "none",
  "payment_options": [],
  "payment_options_verified": false,
  "verification_reference": null
}
```

`public_contact_source` is `none`, `organization` (`organizations.contact_details.phone`) or `property_booking` (`properties.booking_contact_phone` of the original invoice property). An operator must approve publication for fee/support use; no fallback to an owner's private phone is performed.

A payment option is `{method,instructions}`: method is an existing `PaymentMethod` value (`cash`, `upi`, `bank_transfer`, `card`, `cheque`, `other`); instructions is 1–1000 characters; up to 10 options. Nonempty options require `payment_options_verified:true` plus a nonblank verification reference (up to 200 characters). This means a Super Admin has verified actual collection instructions, **not** automated bank/gateway verification. Nothing is configured by default. Existing placeholder frontend UPI/QR instructions are not read by these APIs.

### Discovery contract and configuration checks

Current central adapter expects `success:true`; discovery `events[]` with `event_name`, a truthy `pinned_version` and object `input_schema`; health `available`, `whatsapp_enabled`, `whatsapp_configured`, and for encrypted keys matching `external_tenant_id`. These adapter assumptions require confirmation against the current approved OpenAPI. The supplied guide does not guarantee every optional response field. An absent catalog/schema cannot establish readiness; malformed shapes fail verification.

Use central scopes required by enabled functions: `events:read`, `events:write`, `status:read`, `requests:read`; add `messages:read` for message tracking, `templates:read`/`usage:read` for those admin read functions. `messages:write` is unnecessary. Cancellation/callback support is not implemented against an assumed contract.

Changing mappings or outbound credentials resets verification. Re-discover and verify after central schema/workflow changes. Only explicitly mapped events dispatch; no default central mapping or arbitrary workflow fallback is added. Previously verified legacy mappings without saved schemas still receive local validation; reverify them to persist and enforce the approved central contracts.

## Business lookup API

### Authentication and original execution correlation

Configure the central platform's existing HTTP integration with a **separate lookup credential**, created through the Super Admin UI/API. This credential permits only the two GET projections below. It is not the central outbound integration API key or an owner/browser JWT. Store it in the central secret store, never in template variables or chat messages. Use TLS and deployment access/rate limits. Rotate before expiry; revocation/rotation invalidates the old key immediately.

Required for **both** GETs:

| Location | Name | Type / meaning |
|---|---|---|
| Header | `Authorization` | `Bearer <lookup_key>` returned once by key rotation |
| Header | `X-WhatsApp-Recipient` | Original execution's authorized E.164 recipient; 1–30 input characters, normalized and checked against both original hashed recipient and current consent/contact |
| Query | `external_tenant_id` | Assigned central tenant string, 1–100 characters, must equal authenticated integration scope |
| Query | `request_id` | Original central request ID, 1–256 characters; must identify exactly one accepted local outbox row for that organization/tenant |

The trusted central execution must supply its real original request ID and recipient to the HTTP node. These are execution metadata; `request_id` is not a new field added to `event.data`. Confirm the deployed central HTTP node can bind them before enabling live button branches. No user-entered phone/entity ID substitutes for this context. Allow a bounded retry for the short race between central acceptance and the local accepted-row update; do not broaden authorization if correlation is unavailable.

Lookup authorization reuses current recipient resolution and organization/property controls. The original source must be `rent_invoices`; requested invoice must equal source ID. A resident must still own that invoice; owner access is limited to the primary-owner review event and revalidated current owner. Payment detail additionally requires the exact original `rent.payment.confirmed` context payment ID and matching invoice/resident/property/unit. A payment claim never creates a receipt grant.

A disabled organization/property, revoked consent or changed phone denies lookup. Unassigned/foreign/ambiguous request IDs fail closed. Historical rows created before `recipient_hash` was recorded cannot authorize new machine lookups; no automatic insecure backfill occurs. Mapping verification reset does not itself revoke valid read access. A changed external tenant intentionally prevents old-scope lookups. A former resident need not have an active occupancy assignment to access their own permitted receipt.

### GET `/api/v1/whatsapp/business/invoices/{invoice_id}`

Use for **View Fee Details**, **Check Balance**, **Contact Admin**, **Payment Options**. `invoice_id` is the original event's invoice ID. Returns an allowlisted current projection, never internal intent/payment recovery state or raw user/tenant documents.

Response shape (numbers and IDs below are fictional; optional source fields appear only when present):

```json
{
  "success": true,
  "as_of": "2026-12-16T06:00:00+00:00",
  "data": {
    "invoice": {
      "invoice_id": "000000000000000000000004",
      "invoice_number": "INV-0001",
      "billing_month": "2026-12",
      "due_date": "2026-12-20",
      "total_amount": 8000,
      "paid_amount": 2000,
      "pending_amount": 6000,
      "status": "partially_paid",
      "payment_claimed": false
    },
    "property": {
      "property_id": "000000000000000000000002",
      "property_name": "Example Hostel",
      "unit_id": "000000000000000000000003",
      "unit_label": "201 / 2"
    },
    "balance": {
      "invoice_pending_amount": 6000,
      "resident_outstanding_amount": 6000,
      "resident_under_review_amount": 0
    },
    "administrator_contact": { "available": false },
    "payment_options": { "available": false, "options": [] }
  }
}
```

Actual response fields/types:

| Object | Fields / types |
|---|---|
| Envelope | `success:boolean`, `as_of:string` ISO datetime, `data:object` |
| `data.invoice` | `invoice_id:string`; source-present `invoice_number:string`, `billing_month:string`, `due_date:string`, `rent_amount:number`, `maintenance_amount:number`, `utility_amount:number`, `other_charges:number`, `discount:number`, `total_amount:number`, `paid_amount:number`, `pending_amount:number`, `status:string`, `payment_claimed:boolean` |
| `data.property` | `property_id:string`, `property_name:string`, `unit_id:string`, `unit_label:string` (null possible for incomplete legacy inventory; no invented label) |
| `data.balance` | `invoice_pending_amount:number` (null if source missing), `resident_outstanding_amount:number`, `resident_under_review_amount:number` |
| `data.administrator_contact` | Always `available:boolean`; only when configured and normalizable: `phone:string` E.164, `source:string` (`organization` or `property_booking`) |
| `data.payment_options` | `available:boolean`, `options:array` of `{method:string,instructions:string}`. Empty array when not verified/configured. No payment URL or default payee synthesized. |
| `data.claim` | Owner review only; source-present `status:string`, `amount:number`, `reported_at:string`. No proof, transaction reference, internal notes or other resident data. |

Resident totals are derived across invoices in the **authenticated organization + original invoice resident** with status pending/overdue/partially_paid/under_review; waived/paid invoices are excluded. Under-review amount is the outstanding balance of invoices detected by the shared `payment_under_review()` helper; it is not verified money received and not necessarily the reported claim amount. Totals include that resident's other properties within the organization, while invoice context and its property are individually gated. No unrelated resident is aggregated. Currency is not fabricated; use an approved organization currency/display policy centrally.

### GET `/api/v1/whatsapp/business/payments/{payment_id}`

Use for **Get Receipt**. Requires the same original confirmation request correlation and its exact `event.data.payment_id`.

```json
{
  "success": true,
  "as_of": "2026-12-16T06:00:00+00:00",
  "data": {
    "payment_id": "000000000000000000000005",
    "invoice_id": "000000000000000000000004",
    "receipt_number": "REC-0001",
    "amount": 2000,
    "billing_month": "2026-12",
    "payment_date": "2026-12-16",
    "payment_method": "cash"
  }
}
```

`data.payment_id` is a string; other source-present fields: `invoice_id:string`, `receipt_number:string`, `amount:number`, `billing_month:string`, `payment_date:string`, `payment_method:string`. No transaction proof/reference, notes, receipt URL, KYC or credential is returned. This is actual stored receipt **detail**, not a PDF-download endpoint. Existing `generateRentReceiptPDF()` remains a browser function. Add server PDF delivery only if separately required.

### Read responses and errors

Successful lookups send `Cache-Control:no-store`. `401`: missing/wrong/revoked/expired lookup credential (browser JWT and outbound key rejected). `403`: tenant/recipient/consent/org/property denied. `404`: missing/ambiguous original request or wrong invoice/payment/entity relationship. `422`: missing/invalid required parameters. Errors do not return business data. GET handlers do not approve/reject claims, generate receipts/payments, modify balances or change configuration.

Example central HTTP integration request (variables are supplied securely at deployment/execution, not sample credentials):

```bash
curl --get "$HOUSING_BASE_URL/api/v1/whatsapp/business/invoices/$INVOICE_ID" \
  -H "Authorization: Bearer $LOOKUP_KEY" \
  -H "X-WhatsApp-Recipient: $ORIGINAL_RECIPIENT" \
  --data-urlencode "external_tenant_id=$ASSIGNED_EXTERNAL_TENANT_ID" \
  --data-urlencode "request_id=$ORIGINAL_CENTRAL_REQUEST_ID"
```

Central button behavior: render the returned current data using centrally owned response templates. If lookup is unavailable, state that it is unavailable; original notification data can be presented only as a clearly labeled historical snapshot. Do not silently substitute a guessed contact/payee or claim a snapshot is current.

## All 16 local event payload contracts

The complete field types, required arrays, optional properties and one fictional envelope per event are in [whatsapp-event-contracts.json](whatsapp-event-contracts.json), generated from `whatsapp_contracts.catalog()`. Samples use unprovisioned external tenant and recipient placeholders; do not submit them unchanged. Names below are implemented **local** names; wire `event` is the configured authorized central name.

All events require `organization_id:string`, `organization_name:string`. Scoped events additionally require `property_id`, `property_name`, `unit_id`, `unit_label` as strings. Portal/announcement can omit those four scope/display fields when no applicable assignment exists. Envelope is always `{external_tenant_id:string,event:string,recipient:string,data:object}`. Monetary fields are numbers, IDs are strings, dates are calendar-date strings; billing month is `YYYY-MM`; report/rejection/hold times are ISO datetimes. No secrets/design instructions/URLs are added to these contracts.

| Event | Producer / recipient | Required business data beyond scope | Optional/conditional data |
|---|---|---|---|
| `rent.reminder.upcoming` | Configured pre-due day/time; resident | invoice_id, invoice_number, billing_month, due_date, pending_amount | None |
| `rent.reminder.due_today` | Configured due-date time; resident | Same invoice fields | None |
| `rent.reminder.overdue` | Configured post-due offset; resident | Same invoice fields | None |
| `rent.reminder.follow_up` | Configured follow-up offset or owner `/rent/remind`; resident | Same invoice fields | No manual-origin or custom-message field is exported |
| `rent.invoice.updated` | Single/batch creation or changed due/balance; resident | Same invoice fields + change (`issued`/`revised`) | None |
| `rent.payment.confirmed` | Recorded/approved durable payment and receipt; resident | invoice_id, payment_id, billing_month, amount, receipt_number, pending_amount | No verification-origin/date/method/receipt URL. pending_amount is saved post-payment snapshot. |
| `rent.payment.review_required` | Resident reports current pending claim; primary owner | Invoice fields + resident_name, amount, reported_at | No payment/receipt created merely by reporting |
| `rent.payment.not_verified` | Owner rejects matching claim; resident | Invoice fields + reason, reported_at, rejected_at | None |
| `booking.action_required` | New booking or deferred ready-to-assign check; booking owner | booking_id, status, applicant_name, move_in_date, hold_until | onboarded_tenant_id |
| `booking.status_changed` | Confirm/release/derived expiry; applicant | booking_id, status, move_in_date, hold_until | onboarded_tenant_id |
| `occupancy.updated` | Assignment, transfer, move-out plan or vacate; resident | assignment_id, change | joining_date, booking_id; transfer_id/effective_date/source_property_id/source_unit_id on transfer; planned_vacate_date on plan change (null on clear); vacated_date on vacate |
| `portal.access_ready` | New linked portal account, possibly combined allocation; resident | tenant_id, login_id | Property/unit context when available; assignment_id, joining_date on combined assignment. Never passwords/JWTs/invitation secrets. |
| `maintenance.review_required` | Resident creates open issue; primary owner | request_id, request_number, priority, category, status | None |
| `maintenance.status_changed` | Changed non-open status; linked resident | request_id, request_number, priority, category, status | Resolved/closed can coalesce; internal notes/photos are not exported |
| `agreement.updated` | Created agreement or existing 30-day expiry job; resident (expiry also owner) | agreement_id, agreement_number, start_date, end_date, status, change | No document URL |
| `announcement.published` | Owner opts publication into WhatsApp; selected residents | announcement_id, title, message, target | Property/unit scope when applicable |

The application did not add the four previously proposed future events: `booking.request_received`, `resident.registered`, `occupancy.vacate_reminder`, `maintenance.request_received`. They are not among these 16 and must not be configured as callable local events.

Existing rent defaults are configurable: upcoming 3 days before; due today; overdue 2 days after; follow-up 5 days after, 09:00 IST by default with per-stage overrides/switches and payment-confirmation switch. Reuse HousingApp scheduling; do not create an overlapping central timer. Agreement expiry remains existing fixed 30-day logic at configured deployment send hour, not a newly generalized scheduler. Cross-day catch-up, timezone migration and broadened operational type switches remain policy enhancements.

## Confirmed reliability fixes

| Previous finding | Implemented fix / limits |
|---|---|
| D1: Retry-After shortened at one hour | Server Retry-After is now a lower bound outside capped exponential backoff; 7200-second regression verifies this. |
| D2: Changed retry/uncertain acceptance | Persist encrypted canonical first-submit envelope before HTTP, together with payload and recipient hashes. Unchanged retries replay it under the same key. Changed payload/schema, unreadable snapshot after credential rotation or ambiguous exhaustion becomes reconciliation-required; no new key is generated. A stopped/suppressed row after an earlier uncertain POST retains outcome_uncertain/reconciliation_required flags. |
| D3: Silent polling expiry | Accepted nonterminal rows older than seven days receive tracking_status=expired_unknown; prior delivery status is not fabricated/overwritten. |
| D4: Tracking stopped on verification reset | Accepted polling no longer depends on current dispatch verified flag; it still requires matching external tenant and a resolvable authorized current key. An unavailable/mismatched credential scope is explicit. Old unsent pre-verification events remain suppressed intentionally. |
| D5: Incomplete lifecycle parsing | Persist optional correlation/execution/callback fields, safe structured error code, and singular message_id if supplied. Continue request-aggregate polling; message detail is fetched when returned ID is available and aggregate delivery is absent. No message-list/callback schema was invented. |
| D6: Incomplete schema enforcement | Validate discovered schema syntax/no-network references and cache it at verification. Actual dispatch validates local + discovered schemas, formats and constraints, including missing/mistyped source data; invalid field paths are visible without customer values. Handle malformed central response structures through sanitized adapter errors. |
| D7: Misleading “sent” count | Reminder endpoint/UI now say created/queued, with separate delivery history. Existing reminders_sent response field is retained for compatibility; reminders_queued is added. Neither count means delivered. |

Replay data is AES-GCM protected with a key derived from the high-entropy outbound credential and authenticated against outbox identity; no plaintext key or payload is stored in the new replay field. Rotating that credential can deliberately make an old uncertain replay snapshot unreadable. Reconcile such a row centrally using the original idempotency key/notification ID and available request/correlation IDs; do not re-encrypt an altered body or generate a new key automatically. Legacy rows lacking a frozen snapshot can retry only when the rebuilt fingerprint matches; they cannot authorize the new business reads without an original recipient hash.

Known limits are explicit rather than claimed fixed: no live central OpenAPI/provider verification; no callback receiver or optional cancellation; no guaranteed recall after local disablement; no inferred message IDs when absent; no automatic lookup by idempotency key where the guide documents none; no general multi-process capacity certification, cross-day reminder catch-up or PDF/payment-provider engine. A failed/suppressed local retry after an uncertain earlier submission does not prove the provider never sent it.

## Central Super Admin configuration still required

1. Select the existing HousingApp application and associate the correct existing central tenant; use its assigned external ID and authorized key. Verify the guide's still-unconfirmed association/default-incoming UI controls in the actual deployment.
2. Agree/publish the 16 event contracts (or enable a staged subset) using the supplied catalog and actual data. Map local events explicitly. Allow optional omission and cleared move-out null; do not require unavailable names, links, passwords, phone fields or currency.
3. Create/reuse tenant-owned Modern Branded templates: four rent reminders, invoice issue/revision, payment full/partial, owner claim review, customer rejection; booking action/status; occupancy/onboarding; maintenance; agreements; announcements. Templates may be shared or branched centrally; no one-template-per-event requirement is imposed.
4. Publish/activate appropriate external-event workflows and tenant/application event mappings. Bind real variables, original context and actual central button IDs. Keep unsolicited incoming routing separate and centrally owned.
5. Configure the existing central HTTP integration with the deployed HousingApp HTTPS base, dedicated lookup bearer key and original request/recipient context. Map the two actual GET endpoints above to button responses. Current fee/balance/receipt details use live reads; real contact/payment instructions require deliberate configured sources.
6. Configure/approve sender and provider templates/authorized test recipients centrally. A template saved/published/listed is not automatically approved for proactive delivery. No such setup was performed here.

## Remaining HousingApp deployment configuration

- Install updated backend requirements; deploy frontend/backend together. Keep `WHATSAPP_DELIVERY_ENABLED=false`. The default remains false; no production environment file or credential was edited.
- Provision/preserve server master encryption key and exact central base URL. Use the organization detail panel to configure assigned external ID/key, discover mappings and verify after central provisioning. In-memory/saved examples are not real central provisioning.
- Enable only intended properties and record actual recipient permission/evidence for current phone identities. Applicant and resident are separate consent identities; do not infer parent consent.
- Set the existing rent policy and approve any fixed-window/coalescing behavior. Existing in-process workers and unique indexes remain; ensure workers/indexes are healthy and monitor queue age, failed/uncertain and expired-tracking counts.
- Provision lookup key only when needed, store it centrally and set rotation ownership. Approve public contact source and verify actual payment instructions; otherwise leave them unavailable.
- Apply deployment TLS/access/rate limits and retention/key-recovery policies. No source-data backfill, historical resend or migration of customer settings was performed by this task.

## Validation and end-to-end checklist

Local automated results are recorded below after the final regression run. Test data is fictional, on a separate MongoDB process bound to localhost:27028 with dbpath under `/tmp`; the main regression database is `housing_integration_test`, WhatsApp fixtures use `propertyhub_whatsapp_test`, and bootstrap tests use disposable generated databases on that same isolated server. The central URL is `https://central.invalid/api/v1/integrations/`; responses are mocked, live delivery remains false, and tests that explicitly pass an enabled worker config do so only with mock transports. Existing pre-task edits to the two WhatsApp test files were preserved.

Before any live test, obtain explicit authorization and complete:

- [ ] Approve the current central OpenAPI, event/discovery/status response fields and any optional callback/cancel contract; resolve adapter differences first.
- [ ] Confirm deployed application/tenant association, assigned external ID, scopes, approved templates and active published event mappings through the existing central UI.
- [ ] Discover/verify the exact intended mappings with the real tenant credential; confirm payload variable formats and optional/conditional branches for all enabled events.
- [ ] Select one test property and an actually authorized opted-in recipient (and owner for review); confirm provider/test-sender restrictions and service-window/template eligibility.
- [ ] Verify request_id and original recipient bindings are accessible to central HTTP nodes. Test lookup expiry/revoke, cross-tenant/cross-resident denials, actual current balance, receipt detail and unavailable contact/options behavior.
- [ ] Authorize controlled live delivery explicitly; then test a real business event, observe 202 separately from execution and delivered/read evidence, click every configured button and correlate both sides.
- [ ] Re-run identical logical submission without duplicate message; verify paid/under-review/disabled-property/consent suppression and uncertainty handling. Never change key to force an unknown request through.
- [ ] Check full/partial payment wording and receipt identity; claim report must not imply receipt/payment success. Verify booking/occupancy/maintenance/agreement/announcement branches before broad enablement.
- [ ] Test rollback: disable local dispatch and reconcile already accepted requests; no promise of provider recall. Re-enable/backfill only with a deliberate policy.
- [ ] Record real central/provider evidence, operator/support ownership and unresolved blockers before judging production readiness.

## Files changed in this completion

| Area | Files |
|---|---|
| Organization and integration administration | `backend/app/schemas/organization.py`, `backend/app/api/routes/super_admin.py`, `backend/app/api/routes/whatsapp.py` |
| Scoped business APIs and wiring | `backend/app/api/routes/whatsapp_business.py` (new), `backend/app/main.py`, `backend/app/database/connection.py` |
| Existing client, credentials, event/outbox reliability | `backend/app/services/whatsapp_client.py`, `backend/app/services/whatsapp_credentials.py`, `backend/app/services/whatsapp_delivery.py`, `backend/app/services/whatsapp_events.py` |
| Payload contracts and dependency | `backend/app/services/whatsapp_contracts.py` (new), `backend/requirements.txt` |
| Reminder response wording | `backend/app/api/routes/rent.py`, `frontend/src/pages/owner/RentPage.tsx`, `frontend/src/pages/owner/InvoiceDetailModal.tsx` |
| Operational UI | `frontend/src/components/whatsapp/IntegrationPanel.tsx` (new), `frontend/src/components/whatsapp/DeliveryHistory.tsx` (new), `frontend/src/pages/owner/WhatsAppDeliveriesPage.tsx` (new), `frontend/src/pages/superadmin/OrganizationDetailPage.tsx` |
| UI navigation/client | `frontend/src/App.tsx`, `frontend/src/api/client.ts`, `frontend/src/components/navigation/index.tsx`, `frontend/src/pages/owner/Forms.tsx` |
| New regression coverage | `backend/tests/test_whatsapp_completion.py` (new); pre-existing modifications in test_whatsapp.py/test_whatsapp_credentials.py were preserved byte-for-byte |
| Maintained handover | `README.md`, `docs/WHATSAPP_INTEGRATION.md` (new), `docs/whatsapp-event-contracts.json` (new) |

No existing business trigger was rebuilt. No central source, Meta configuration, deployed environment file, customer record, existing recipient preference, mapping or credential was edited. Runtime tests and key/settings API exercises used only fictional records on the disposable test MongoDB. Historical assessment/configuration documents and the two supplied DOCX references were preserved.

### Recorded local validation results

| Check | Result |
|---|---|
| Full serial backend regression (`pytest backend/tests -q`) | **109 passed**, 0 failed (isolated MongoDB on localhost:27028, `WHATSAPP_DELIVERY_ENABLED=false`) |
| Dynamic WhatsApp config suite (`test_whatsapp_dynamic_config.py`) | **9 passed**: covers auto-discovery on org create, zero manual event/variable mapping, 2 orgs with distinct event catalogs, dynamic template/schema evolution, missing required vs optional fields, unknown/ambiguous rejection, property inheritance & opt-outs, legacy migration without history resend, and central unavailability resilience |
| Core WhatsApp & credential suites (`test_whatsapp.py`, `test_whatsapp_credentials.py`, `test_whatsapp_completion.py`) | **77 passed**: covers all 16 business producers, partial/full payments, lookup APIs/revocation, idempotent encrypted replay, lifecycle tracking, and AES-256-GCM credentials |
| Frontend production build (`npm run build`) | TypeScript check (`tsc`) and Vite/PWA production build succeeded cleanly (`dist/` built) |
| Repository hygiene (`git diff --check`) | Verified clean whitespace/diff markers after final edits |

No live central discovery, deployed sender/template approval, central HTTP-node context binding or provider delivery was tested. No browser-driven UI smoke test was performed; frontend validation is the production build. These remain explicit limits, not production readiness evidence.

To reproduce, start a separate disposable MongoDB on localhost:27028 with storage under `/tmp`, and seed **only** `housing_integration_test` with fictional `backend/seed.py` data using the same environment below. Never point the fixture suites at a shared/deployed MongoDB: their setup intentionally creates/deletes records and indexes, and WhatsApp fixtures override the database name on that server.

```bash
MONGODB_URL=mongodb://127.0.0.1:27028 \
MONGODB_DATABASE=housing_integration_test \
WHATSAPP_DELIVERY_ENABLED=false \
WHATSAPP_API_BASE_URL=https://central.invalid/api/v1/integrations/ \
UPLOAD_DIR=/tmp/housing-integration-test-uploads \
backend/venv/bin/python -m pytest backend/tests -q
```

Run test suites sharing the fixture database serially. The supplied production URLs/credentials are never used by these test commands. Optional provider callbacks/cancellation and real end-to-end testing require separate approved contracts and explicit authorization.

Read-only configuration-presence checks found no master key or exported legacy outbound integration credentials available to this session; the backend environment file also supplies no master key. Both available settings profiles resolve live delivery to false. No secret values were printed and no production database was queried. Consequently real authorized central event discovery/verification could not be performed here; provision the assigned tenant/key through the existing secure configuration workflow and verify against the approved central OpenAPI before live acceptance testing.

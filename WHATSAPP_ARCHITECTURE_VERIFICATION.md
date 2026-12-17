# WhatsApp Architecture Verification

Review date: 16 December 2026. Scope: the current HousingApp working tree, its existing frontend build, documentation and retained local test evidence. **Verification only: no application source, existing documentation, environment file, database configuration, business record or integration credential was changed. No live WhatsApp messages were sent.** Supporting screenshots are new review artifacts.

## 1. Verdict

**The implementation partially matches the required architecture.** The messaging boundary, organization entitlement, inherited property controls, encrypted outbound credentials, Super Admin administration, outbox/retry checks and secured business lookups are present. The required complete flag-based control model is not yet fully implemented.

The material findings are:

1. **Five of 16 events have dedicated notification policy switches.** The other 11 can be disabled by removing their mappings, but have no independent notification-type flag. Removing a mapping resets verification for the whole integration; it is not equivalent to changing one preserved policy switch.
2. **Organization disablement prevents new event submissions but does not guarantee zero central API requests.** Accepted-request polling does not check organization entitlement/status/property flags; authorized manual discovery/verification also remains callable while disabled. This partly reflects the earlier decision to preserve reconciliation, but does not satisfy the present requirement if interpreted literally as no outgoing central requests.
3. **Agreement expiry timing is partly hardcoded:** 30 days before expiry and a deployment-wide send hour; no per-organization agreement notification switch, offset or time UI exists. Rent timings are already configurable and should not be classified as hardcoded simply because they have defaults.
4. **Assigned external tenant ID is configurable in the organization detail panel and backend, but absent from the existing organization create/edit modals.** Those modals also do not contain the full discovery/mapping/verification/consent interface. A valid multi-step route exists; a complete single-modal configuration flow does not.
5. **The organization status gate allows missing/null status as a legacy exception.** Suspended/inactive are blocked, but literal `status=active` is not the exclusive eligibility rule.
6. **Live deployment/central verification is unverified.** Both available local settings profiles resolve delivery to false and expose no configured master key. The encryption code exists, but new encrypted key configuration needs the master key provisioned by operations. No production database, real central catalog or deployed credential was inspected.

These are review findings, not fixes. No new integration, duplicate scheduler, event policy implementation, central platform change or migration was introduced during this review.

## 2. Verification method and status meanings

Read [the integration handover](docs/WHATSAPP_INTEGRATION.md), [all 16 machine-readable contracts](docs/whatsapp-event-contracts.json), [README](README.md), and the corresponding frontend/backend code. Compared code with the previously retained test logs and JUnit results.

Fresh verification comprised:

- Actual existing frontend build rendered in headless Chromium with **fictional local API fixtures**, no real authentication credentials and no backend connection. Ten screenshots capture existing controls; 16 event-mapping selectors were counted in the DOM. All 32 recorded application API requests were GETs to the local fixture server; write methods were blocked. No Save/Create/Verify/credential-rotation action was submitted. No JavaScript exceptions were recorded in the successful capture sessions.
- **15 passing local probe checks** using the actual backend functions with in-memory collections/fake clients, including two existing pure contract regression functions. No MongoDB connection, startup/index initialization, actual central HTTP call or configuration mutation was required. `httpx.MockTransport` handled the one simulated discovery request.
- Read-only settings-presence checks: `settings.WHATSAPP_DELIVERY_ENABLED=false` and `Settings(_env_file='backend/.env').WHATSAPP_DELIVERY_ENABLED=false`. Both have no configured `WHATSAPP_MASTER_KEY`. Secret values were never printed. This does not inspect a separately running process's environment or establish deployed-server state.
- Existing database-backed suites were **not rerun** because their fixtures insert/delete records and initialize indexes. Prior results are explicitly separated from fresh checks below.

Status labels throughout this report:

| Label | Meaning in this review |
|---|---|
| **Implemented and verified** | Supported by actual code plus the cited local probe, browser rendering or retained test assertions/results. This never means live provider/deployed verification. |
| **Implemented but not verified** | A code path exists, but its real central/deployed execution was not established. |
| **Partially implemented** | A requirement has real support but one or more requested conditions/locations are absent or behave differently. |
| **Missing** | No dedicated implementation of the specified feature was found. |

## 3. Requirement-by-requirement results

| Requirement | Status | Evidence and qualification |
|---|---|---|
| Super Admin independently enables/disables each organization through creation/editing | **Implemented and verified** | `OrganizationsPage.tsx:90` create handler, `:449` create toggle, `EditOrganizationModal` at `:682`, edit payload at `:749`; backend `super_admin.py:create_organization` at `:152`, `update_organization` at `:287`. Organization ID scopes each update. Screenshots 01–03. |
| Integration API key configuration | **Implemented and verified** | Password controls in both modals and detail `IntegrationPanel`; `_encrypt`, `prepare_credential`, `save_credential` in `whatsapp_credentials.py:40/81/110`; retained credential tests cover ciphertext-only storage, tenant binding and rotation. Master-key provisioning is a separate unmet environment prerequisite here. |
| Assigned external tenant ID in organization creation/editing UI | **Partially implemented** | Backend accepts `whatsapp_external_tenant_id`; detail panel exposes it. Original create/edit modal payloads do not send it and contain no assigned-ID field. Default creation uses Client Code; an already configured mapping's ID is preserved on rotation. Screenshots 01/02 versus 04. |
| Discovery and configurable event mappings | **Implemented and verified** | `IntegrationPanel.tsx:75` discovery, `:79` selectors, `:87` save; `whatsapp.py:45/129` mapping/proxy endpoints. Browser counted 16 selectors with fictional catalog responses. Actual authorized central catalog is not verified. |
| Integration verification mechanism | **Implemented and verified** | `whatsapp.py:90` checks health, pinned catalog entries, schema compatibility and saves schema snapshots; retained verification/schema tests. No template/workflow IDs are hardcoded locally. |
| Successful verification against current real central tenant/OpenAPI | **Implemented but not verified** | Existing adapter assumptions and UI button are present; real tenant credential/catalog/provider evidence is unavailable in this review. A local `verified` flag is not live delivery certification. |
| Independent notification-type controls for all 16 events | **Partially implemented** | Five dedicated rent switches; 11 mapping-only controls. Exact event matrix in section 7. No generic event-policy flag is read in the dispatch path. |
| Configurable rent times/day offsets | **Implemented and verified** | `WhatsAppRentNotifications`, `RentNotificationFields`, `update_organization`, `schedule_daily`, `scheduled_reminder_time`; screenshot 03 and retained schedule tests. |
| Configurable agreement notification offset/time per organization | **Partially implemented** | Existing expiry scheduler uses literal 30 days and deployment `WHATSAPP_SEND_HOUR`; no agreement policy UI/organization override. |
| Recipient eligibility and consent management | **Implemented and verified** | `configure_recipient`, `recipient_directory`, `recipient_phone`; screenshot 06, retained permission/current-phone/audit tests and fresh consent-off probe. Evidence is an admin assertion, not an implemented OTP verification. API evidence fields remain optional for older clients. |
| Integration status and delivery/failure history | **Implemented and verified** | Detail verification status and shared `DeliveryHistory`; owner/admin scoped history endpoints, retained request/lifecycle/uncertainty tests; screenshots 05/10. Screenshot history is an empty fictional fixture, not provider evidence. |
| Outbound integration key encrypted and absent from GET responses/frontend logs | **Implemented and verified** | AES-GCM with organization/external-tenant associated data; write-only Pydantic fields, explicit GET projections, sanitized validation/provider errors; credential tests. No credential logging was found in the reviewed frontend. No real secret was used to audit deployed/proxy logs. Legacy environment references store a reference, not a plaintext key. |
| One server-configured central base URL | **Implemented and verified** | `Settings.WHATSAPP_API_BASE_URL`, `whatsapp_client.py:platform_http`; no per-organization/property base URL field or UI. HTTPS validation rejects embedded credentials/query/fragment. |
| Organization disabled: normal business operations continue | **Implemented and verified** | Business writes persist local data/intents without submitting HTTP in business routes; worker sends separately. Fresh `require_owner` probe allows a business POST for an active organization with WhatsApp false; prior payment/business suites support normal operation. |
| Organization disabled: no new WhatsApp event submission | **Implemented and verified** | `delivery_context:130` returns `organization_disabled` before payload/recipient/mapping submission; re-used on retries. Fresh organization-off probe and retained dispatch/retry tests. |
| Organization disabled: zero outgoing central API requests of any kind | **Partially implemented** | Existing accepted polling and explicit admin discovery/verification do not use that entitlement gate. Fresh fake-client/MockTransport probes reproduce both exceptions. Section 9 explains the policy conflict. |
| Independent property flag for hostel/PG/building | **Implemented and verified** | Shared `properties.whatsapp_enabled`, create/update schema/routes, `AddPropertyPage`, `EditPropertyModal`, dispatcher property checks; screenshots 07–09 and property-off probe. `property_type` supports hostel/PG and other types on the same property model. |
| Properties inherit organization key/mappings; no separate property integration | **Implemented and verified** | Dispatcher resolves integration only by organization ID; property schemas contain the flag, not integration credentials/templates/workflows. See sections 5/6. |
| Property cannot override disabled organization | **Implemented and verified** | Organization gate precedes property resolution; fresh test uses property=true and organization=false and receives `organization_disabled`. Owners may save an ineffective property preference without changing organization entitlement. |
| Global flag enforced in backend | **Implemented and verified** | `process_delivery:182` and `track_delivery:296` return immediately when global false. Fresh dispatcher probe asserts zero storage/client access. Manual admin configuration endpoints are outside this gate. |
| Active organization required | **Partially implemented** | `delivery_context:135` permits both `None` and `active`; fresh null-status probe confirms it. Suspended/inactive are blocked. Same legacy allowance exists in scheduler and business lookups. |
| Type flag enforced before send for every event | **Partially implemented** | Dedicated type check only for reminder prefixes and payment confirmation (`delivery_context:144`). Other types rely on mapping presence/common gates/current business state. |
| Credential availability and verified mapping enforced | **Implemented and verified** | `process_delivery:218` requires verified mapping, resolvable key, external ID and mapped name; rejects pre-verification events and validates data. Remote revocation/provider validity still requires real platform responses. |
| Consent and current business state checked before dispatch/retry | **Implemented and verified** | `delivery_context`, `recipient_phone`, `business_data`, `rent_data`; retained paid/claim/property/phone/retry tests plus fresh consent-off probe. Applies only to implemented policy fields. |
| Super Admin owns entitlement/credentials/mappings/policies | **Implemented and verified** | `require_super_admin` dependencies on organization/configuration/consent/lookup-key/business-settings routes. Owners/residents cannot use those APIs; fresh role-function probe and prior endpoint tests. |
| Owner permissions limited to scoped property operations/history | **Implemented and verified** | `require_owner` resolves organization; property filters include organization ID; history forces owner organization. Existing cross-organization tests cited below. |
| Residents cannot access integration configuration/credentials | **Implemented and verified** | Admin endpoints require Super Admin; owner history requires owner; frontend shells gate routes. A resident/browser JWT is not a machine lookup token. |
| Machine lookups use separate auth, correlation and recipient authorization | **Implemented and verified** | `whatsapp_business.py:103/116` and retained lookup denial/expiry/rotation tests. No current deployed central HTTP-node context binding was verified. |
| No claim that disablement recalls accepted messages | **Implemented and verified** | Handover/README explicitly distinguish local submission gates from accepted central executions. No recall/cancel endpoint implementation is presented as working. |
| Central owns templates/workflows/buttons/Meta/delivery/cost monitoring | **Implemented and verified** | Local outbound client uses central event API; no local graph/designer/button router/direct Meta client found. Template/usage catalog reads are central API proxies, not local ownership of those systems. |
| No central source/database access required by HousingApp | **Implemented and verified** | Runtime integration depends on HTTPS API and local app MongoDB only. This review required neither central source nor any database connection. |

## 4. Actual architecture

```mermaid
flowchart TD
  SA[Super Admin] --> ORG[Organization entitlement, key, external ID, mappings, rent policy]
  OWNER[Organization owner] --> PROP[Property WhatsApp preference]
  BIZ[Existing business action or local scheduler] --> INTENT[Business record plus whatsapp_pending intent]
  INTENT --> OUTBOX[Organization-scoped durable outbox]
  ORG --> GATE[Backend dispatch and retry checks]
  PROP --> GATE
  OUTBOX --> GATE
  GATE --> EVENTS[POST central integrations/events]
  EVENTS --> CENTRAL[Central templates, workflows, buttons, delivery and cost monitoring]
  CENTRAL --> STATUS[Request/message status APIs]
  STATUS --> TRACK[Local accepted-request reconciliation and history]
  CENTRAL --> LOOKUP[Dedicated authenticated read-only business lookup]
  LOOKUP --> LOCAL[Current scoped HousingApp invoice/payment/contact data]
```

Relevant source: `backend/app/main.py:lifespan` starts `run_whatsapp`; `whatsapp_events.py:append_intents/enqueue/drain_intents/schedule_daily`; `whatsapp_delivery.py:process_delivery/track_delivery`; `whatsapp_client.py:WhatsAppClient`; `whatsapp_business.py:context`.

The actual timing workers are local asyncio tasks started with the backend, not a second central scheduling engine. `run_whatsapp` still recovers pending business payments, drains intents and scans local schedules while global delivery is false. Queue creation is not a send. No central API request is needed to continue normal invoice, payment, occupancy or maintenance transactions when the WhatsApp feature is disabled.

## 5. Frontend routes, components and screenshots

### Routes and components

| Route / entry | Actual component and function | Responsibility |
|---|---|---|
| `/super-admin/organizations` → New Organization | `frontend/src/pages/superadmin/OrganizationsPage.tsx:OrganizationsPage`, `handleCreateOrg`; `WhatsAppKeyField` | Organization entitlement and initial key. No assigned-ID or full integration-configuration fields in create modal. |
| `/super-admin/organizations` → Edit | Same file `EditOrganizationModal`, `RentNotificationFields`, `readRentReminderSettings` | Entitlement, optional replacement key, five rent switches/time/day settings. No assigned-ID field. |
| `/super-admin/organizations/:orgId` | `frontend/src/pages/superadmin/OrganizationDetailPage.tsx:146` embeds `frontend/src/components/whatsapp/IntegrationPanel.tsx` | Assigned ID/key, organization toggle, discovery, 16 mappings, verification, consent directory, separate lookup credentials/business settings and admin history. Rent policy editor is on the list Edit modal, not this panel. |
| `/owner/properties/new` | `frontend/src/pages/owner/Forms.tsx:AddPropertyPage`, flag at `:438` | Property flag defaults false. No integration key/template/workflow fields. |
| `/owner/properties/:propertyId` → Edit Building | `frontend/src/pages/owner/PropertyDetailPage.tsx` embeds `frontend/src/components/properties/EditPropertyModal.tsx`, flag at `:249` | Independent property preference, persisted by property update API. |
| `/owner/whatsapp` | `frontend/src/pages/owner/WhatsAppDeliveriesPage.tsx`, shared `DeliveryHistory.tsx` | Organization-scoped history, optional property filter and pagination. |
| Navigation/guards | `frontend/src/App.tsx:87/101/124`, `components/layout/SuperAdminShell.tsx`, `components/layout/AppShell.tsx`, `contexts/AuthContext.tsx` | Super Admin and owner route gates; server APIs enforce authority independently. |
| API bindings | `frontend/src/api/client.ts:whatsappApi`, `superAdminApi`, `propertyApi` | App API calls; central credential/base URL never sent directly from browser to central service. |

### Screenshot provenance

These are **screenshots of the existing rendered frontend**, not generated designs, deployed customer screens or live backend acceptance evidence. The organization/property names and central names are fictional fixtures; the `FIXTURE-NOT-PROVISIONED` identifier is not an assigned tenant. The masked key indicator is a fixture-configured placeholder; no actual integration/lookup secret was entered or displayed. Checkbox changes were browser state only and were never saved.

| Screenshot | Verified visible evidence |
|---|---|
| [01 — Super Admin create](docs/whatsapp-verification-images/01-super-admin-create.png) | Existing create modal: WhatsApp Alerts checkbox and key field; no assigned external ID or schedules. |
| [02 — Super Admin edit](docs/whatsapp-verification-images/02-super-admin-edit.png) | Existing edit modal entitlement/key controls. |
| [03 — Notification switches and schedules](docs/whatsapp-verification-images/03-rent-type-schedules.png) | Exactly four reminder switches plus payment confirmation, configurable offsets/default/per-rule times. |
| [04 — Detail integration panel](docs/whatsapp-verification-images/04-super-admin-integration.png) | Assigned ID/key, organization state, discovery and mapping controls. |
| [05 — Mapping/verification controls](docs/whatsapp-verification-images/05-mappings-and-verification.png) | Remaining mapping selectors, Save mappings and Verify saved integration. Sixteen selectors counted across the whole panel. |
| [06 — Consent management](docs/whatsapp-verification-images/06-consent.png) | Recipient role/search/source/reference controls; no real recipient data. |
| [07 — Property edit, enabled](docs/whatsapp-verification-images/07-property-edit-enabled.png) | Actual Edit Property/Building modal with independent checkbox and no integration key. |
| [08 — Property edit, disabled unsaved](docs/whatsapp-verification-images/08-property-edit-disabled-unsaved.png) | Same checkbox toggled only in browser; no save/API write. |
| [09 — Property creation](docs/whatsapp-verification-images/09-property-create.png) | Property creation WhatsApp checkbox. |
| [10 — Owner history](docs/whatsapp-verification-images/10-owner-history.png) | Owner-scoped history UI and property selector; fixture history is empty. |

![Super Admin notification policies and times, fictional fixture](docs/whatsapp-verification-images/03-rent-type-schedules.png)

![Super Admin integration configuration, fictional fixture](docs/whatsapp-verification-images/04-super-admin-integration.png)

![Property WhatsApp flag, fictional fixture](docs/whatsapp-verification-images/07-property-edit-enabled.png)

## 6. Database fields and inheritance

No database was connected to for this review. The collection/field evidence below comes from schemas, write/read code and index definitions, not an audit of deployed records.

| Local collection/configuration | Exact fields relevant to this review | Enforcement / ownership |
|---|---|---|
| Server `Settings` / environment | `WHATSAPP_DELIVERY_ENABLED` (default false), `WHATSAPP_API_BASE_URL`, `WHATSAPP_MASTER_KEY`, `WHATSAPP_SEND_HOUR` | Deployment-controlled. One central URL for all organizations; not a property/org override. |
| `organizations` | `_id`, `status`, `organization_code`, `owner_user_id`, `settings.feature_whatsapp`, `settings.whatsapp_rent_notifications` | Super Admin manages entitlement/policy. `organization_code` is only a backward-compatible external-ID default, not the authority when an assigned ID is configured. |
| `organizations.settings.whatsapp_rent_notifications` | `delivery_time`; `upcoming.enabled/days/delivery_time`; `due_today.enabled/delivery_time`; `overdue.enabled/days/delivery_time`; `follow_up.enabled/days/delivery_time`; `payment_confirmation` | The only dedicated notification policy model. Default switches true; absent saved policy inherits validated defaults. |
| `properties` | `_id`, `organization_id`, `property_type`, `whatsapp_enabled` (default false), optional `booking_contact_phone` | Owner manages own organization's property preference. No separate key, central tenant mapping, templates or workflows in property schemas. |
| `whatsapp_integrations` | `_id` = string organization ID; `external_tenant_id`, `events`, `verified`, `verified_at`, `contracts`, `encrypted_api_key`, `credential_version`, `credential_validated_at`, `updated_at`; legacy `credential_ref` | Organization-level integration only. Unique external tenant index; property dispatch inherits this record. `events` maps local name to authorized central name. |
| `whatsapp_recipients` | `organization_id`, `role`, `recipient_id`, `phone`, `enabled`, `updated_at`, `updated_by`, `consent_source`, `consent_reference`, bounded `history` | Unique org/role/recipient index; current phone and enabled state checked at dispatch/lookup. Roles are tenant, owner, applicant. |
| Business collections | `whatsapp_pending` in `rent_invoices`, `room_bookings`, `tenant_assignments`, `tenants`, `maintenance_requests`, `rental_agreements`, `announcements` | Durable intents accompany business state; no WhatsApp template or central execution engine stored here. |
| `whatsapp_outbox` | `_id`/`idempotency_key`, `organization_id`, `property_id`, `source_property_id`, `unit_id`, `source`, `source_id`, `event`, `stage`, `version`, `role`, `recipient_id`, `context`, `when`, `state`, `attempts`, `available_at`, lease and payload/recipient hashes, encrypted replay snapshot, acceptance/request/message/lifecycle/tracking fields | Local submission/reconciliation state. Serialized owner history excludes phone, contents, ciphertext and credentials. |
| `whatsapp_integrations` business-read settings | `lookup_key_hash`, `lookup_key_expires_at`, update actor/time; `business_settings.public_contact_source`, `payment_options`, `payment_options_verified`, `verification_reference`, verification/update metadata | Separate machine read credential and approved actual business data. Not messaging templates or conversation/button configuration. |

Source: `backend/app/schemas/organization.py:17/40/54/75`, `schemas/property.py:28/62`, `api/routes/super_admin.py:193/314`, `services/whatsapp_credentials.py:40/81`, `api/routes/whatsapp.py:151`, `api/routes/whatsapp_business.py`, `database/connection.py:129`.

### Effective hierarchy

For a **new outbound event attempt**, the effective rule is:

```text
GLOBAL DELIVERY TRUE
  AND organization exists
  AND organization.settings.feature_whatsapp IS TRUE
  AND organization.status IN (active, null/missing legacy allowance)
  AND applicable property.whatsapp_enabled IS TRUE
      [transfer may additionally require origin property TRUE]
  AND implemented notification-type policy allows it
      [five rent policies only; other events have no dedicated policy]
  AND source/state/recipient are still eligible
  AND current phone has matching enabled organization/role/recipient consent
  AND organization mapping is verified, credential is resolvable,
      external ID and mapped event exist, and event is not pre-verification
  AND actual data matches local and available saved central schema
  AND original idempotency/replay identity remains safe
```

**Inheritance:** property preference → property `organization_id` → `whatsapp_integrations._id`; same organization key, external ID and mappings for every property. A saved property=true never changes or overrides organization=false. Owners have no organization entitlement/mapping update authority.

**Property-scope exception:** unassigned `portal.access_ready` and organization-wide announcement recipients can have no property/unit. `property_context:115` explicitly allows that organization-only context without checking a property switch. This does not bypass organization entitlement, but a requirement that every message have an enabled property would need a different approved rule. Cross-property transfer checks both destination and applicable origin; one-property transfer checks that property.

## 7. Notification-type controls for all 16 events

All 16 names exist in `whatsapp_events.py:EVENT_FIELDS` and the generated JSON catalog. Their **mapping presence** is checked for every dispatch. The table distinguishes a real policy switch from deleting mapping configuration.

Policy paths below are relative to `organizations.settings.whatsapp_rent_notifications`. Every row also inherits the global/org/property/consent/business/mapping guards. The status assesses the requested independent notification-type control, not whether the business event exists.

| Exact local event | Dedicated policy field | Trigger/timing | Control status |
|---|---|---|---|
| `rent.reminder.upcoming` | `upcoming.enabled` | Configurable `upcoming.days` before due date; stage time override or default | **Implemented and verified** |
| `rent.reminder.due_today` | `due_today.enabled` | Due date, configurable stage/default time | **Implemented and verified** |
| `rent.reminder.overdue` | `overdue.enabled` | Configurable `overdue.days` after due date; stage/default time | **Implemented and verified** |
| `rent.reminder.follow_up` | `follow_up.enabled` | Configurable days/time; also governs owner manual follow-up | **Implemented and verified** |
| `rent.invoice.updated` | **Missing** | Immediate issue/material revision; no invoice-specific policy flag | **Partially implemented — mapping only** |
| `rent.payment.confirmed` | `payment_confirmation` | Immediate durable full/partial recorded/approved payment | **Implemented and verified** |
| `rent.payment.review_required` | **Missing** | Immediate current payment claim alert to owner | **Partially implemented — mapping only** |
| `rent.payment.not_verified` | **Missing** | Immediate current rejected claim notification | **Partially implemented — mapping only** |
| `booking.action_required` | **Missing** | New request or deferred ready-to-assign check | **Partially implemented — mapping only** |
| `booking.status_changed` | **Missing** | Confirm/release, or expiry at actual stored hold deadline | **Partially implemented — mapping only** |
| `occupancy.updated` | **Missing** | Assignment, transfer, move-out plan/vacate transitions | **Partially implemented — mapping only** |
| `portal.access_ready` | **Missing** | New portal account, optionally combined allocation | **Partially implemented — mapping only** |
| `maintenance.review_required` | **Missing** | Resident creates open maintenance issue; owner receives | **Partially implemented — mapping only** |
| `maintenance.status_changed` | **Missing** | Current meaningful non-open status; resident receives | **Partially implemented — mapping only** |
| `agreement.updated` | **Missing** | Creation, or expiry exactly 30 days ahead at deployment send hour | **Partially implemented — mapping only** |
| `announcement.published` | **Missing organization type switch** | Manual publication with `announcements.send_whatsapp=true` | **Partially implemented — mapping plus owner publication opt-in** |

`announcements.send_whatsapp` is a real per-publication opt-in, but is owner-controlled and does not replace the required Super Admin notification policy. Other product settings such as `feature_agreements` are not consulted as WhatsApp notification-type flags.

Deleting a mapping is an actual working event-specific stop: `mapped_event` becomes absent and dispatcher suppresses it. However, `configure_integration` resets `verified=false` and clears `verified_at` for **the whole organization integration**. Other events cannot dispatch until reverified; earlier queued intents can then be suppressed by the new verification cutoff. Thus mapping removal is configuration-level control with broader effects, not a complete independent policy-switch implementation.

### Timing evidence

- Rent defaults: 09:00 IST; upcoming 3 days before; due today; overdue 2 days after; follow-up 5 days after. `RentReminderWithOffset.days` permits 1–365; times are validated HH:MM; default/per-stage times and booleans are persisted and merged through the Super Admin organization update API.
- `schedule_daily` uses saved policy offsets/times, and `delivery_context` re-evaluates them for queued reminders/retries. Under-review reminders defer five minutes within the same local day; paid/waived/zero-balance or outdated-date reminders stop. The existing late-day cutoff/coalescing behavior is distinct from a notification-policy UI.
- The agreement job at `whatsapp_events.py:227` uses literal `today + timedelta(days=30)`. `business_data` also contains a 30-day eligibility window. `WHATSAPP_SEND_HOUR` is a server setting, not a per-organization time/offset. No agreement schedule editor exists.
- Booking expiry uses actual `hold_until`; a hold-duration business rule is not a second notification scheduler. Immediate lifecycle events have no offset by design. No second scheduler should be introduced to fix policy gaps.

## 8. Backend API endpoints and permissions

All paths below are prefixed `/api/v1`. Server role checks are authoritative; screenshot role selection is only a fictional browser fixture and is not security evidence.

| Method/path | Server permission / isolation | Review result |
|---|---|---|
| `POST /super-admin/organizations` | `Depends(require_super_admin)`; unique organization creation | **Implemented and verified** in existing tests/code; encrypted key requires master secret |
| `GET/PUT /super-admin/organizations/{org_id}` | Super Admin, selected organization ID | **Implemented and verified**; rent policy update is not an owner API |
| `GET/PUT /super-admin/organizations/{org_id}/whatsapp` | Super Admin + organization existence; mapping keyed by canonical organization ID | **Implemented and verified** locally; GET projection excludes keys/hash/ciphertext |
| `POST /super-admin/organizations/{org_id}/whatsapp/verify` | Super Admin + configured scoped key; discovery compatibility/CAS check | **Implemented and verified** with retained mocks; **real central result unverified** |
| `GET /super-admin/organizations/{org_id}/whatsapp/platform/{operation}` | Super Admin; operations events/templates/usage/health; scoped outbound key/query | **Implemented and verified** code/mock; no organization/global-off guard on the manual outbound read |
| `GET /super-admin/organizations/{org_id}/whatsapp/recipients` | Super Admin; organization-filtered tenant/user/applicant directory; primary-owner legacy exception | **Implemented and verified** in existing tests/UI |
| `PUT /super-admin/organizations/{org_id}/whatsapp/recipients/{role}/{recipient_id}` | Super Admin; recipient exists in org; current phone must match to enable | **Implemented and verified** in prior tests; backend evidence source/reference optional |
| `GET /super-admin/organizations/{org_id}/whatsapp/deliveries` | Super Admin; selected org exists; delegates to shared scoped history | **Implemented and verified** locally |
| `GET /whatsapp/deliveries` | `Depends(require_owner)`; always owner org; validates optional property ownership | **Implemented and verified** in prior isolation/history tests; no contents/secret exposure in projection |
| `POST /properties`, `PUT /properties/{property_id}` | `require_owner`; create pins organization, update filters property ID + owner organization | **Implemented and verified** code/prior tests. Resident cannot change flag; body cannot change organization/credentials through property schema. |
| `POST/DELETE /super-admin/organizations/{org_id}/whatsapp/lookup-key` | Super Admin; separate generated token, hash-only storage, expiry/revocation | **Implemented and verified** in prior tests; generated lookup token intentionally returned once to authorized admin, unlike write-only outbound API key |
| `GET/PUT /super-admin/organizations/{org_id}/whatsapp/business-settings` | Super Admin; selected organization integration | **Implemented and verified** in prior tests. Business contact/instructions configuration does not create message designs. |
| `GET /whatsapp/business/invoices/{invoice_id}` | Separate machine auth plus original request/tenant/recipient/entity context | **Implemented and verified** with existing lookup tests; no real central HTTP-node call verified |
| `GET /whatsapp/business/payments/{payment_id}` | Same machine context; exact original payment-confirmation payment ID and matching invoice/resident/scope | **Implemented and verified** with existing lookup tests; read-only stored receipt detail, not generated URL |

Primary references: `api/dependencies/auth.py:58/93/131`; `api/routes/super_admin.py:152/287`; `api/routes/whatsapp.py:36/46/90/130/152/188/216/245`; `api/routes/properties.py:42/132`; `api/routes/whatsapp_business.py:40/56/84/93/103/116/159/197`.

### Credentials and machine authorization

`whatsapp_credentials._encrypt` uses AES-GCM with server master key, fresh nonce and organization/external-tenant associated data. `OrganizationCreate/Update.whatsapp_api_key` is excluded from serialization; GET integration projection contains only safe configuration metadata. The organization validation exception handler strips submitted input, and platform exceptions do not return provider bodies. Legacy `credential_ref` resolves server environment only. No property has its own credential resolver.

Lookup credentials are distinct from the integration API key: a generated token is returned once with no-store to Super Admin, stored as hash with expiry and actor/time, and accepted only by the two machine GETs. Browser JWTs and outbound integration keys are rejected by `service_identity`. `context` enforces external tenant → authenticated org, unique accepted original request, current source invoice, original role/recipient, current active account/consent/phone hash, and property/unit relationships. Receipt detail adds the original context payment ID. Resident totals filter both organization and that original invoice's tenant. No lookup can request another invoice/resident by substituting the path ID.

These business-read gates intentionally do not require global delivery=true; a global send pause is not the machine-auth mechanism. Organization/property/consent disablement does deny lookup. Already accepted central workflows may still have original cached event context; HousingApp does not own those response branches.

## 9. Dispatch, retry and disabled-state behavior

### Actual attempt path

1. `process_delivery` checks the global flag before claiming a row.
2. It leases a due queued/retry/expired-sending row, checks age/retry budget and calls `delivery_context` again for every eligible attempt.
3. `delivery_context` resolves current organization entitlement/status and source; applicable property/transfer scope; implemented rent policy and scheduled date; current business eligibility; matching current recipient consent/phone.
4. Dispatch resolves the verified organization integration and mapped event, enforces verification cutoff, validates local/saved central schemas and protects the same logical payload/key. No per-property credential or central object ID fallback exists.
5. Only then does the client submit `POST /events`. Acceptance becomes local `accepted`; it is not delivery. Changed/ambiguous retries can require reconciliation instead of blindly posting a different body/key.

Changing organization/property/implemented type/consent flags after queueing can suppress or defer an unsent/retry item; previously uncertain attempts retain uncertainty metadata. Returning to enabled does not automatically replay every suppressed historical row.

### The zero-outbound-requests exception

`track_delivery` checks only global delivery=false as an early flag guard. It selects accepted rows and resolves integration by organization/external tenant, without querying current `organizations.settings.feature_whatsapp`, organization status or property flag. This allows reconciliation after those flags change. A fresh fake-client test with organization=false and global=true still invoked `client.tracking` once.

`inspect_platform` and `verify_integration` also allow an authorized Super Admin to make central GETs while organization alerts are off, and `IntegrationPanel` leaves those action buttons available independent of `enabled`. A fresh MockTransport test invoked one central-discovery GET for a disabled organization while the actual settings global flag remained false. Enabling or rotating credentials can additionally perform a status check before entitlement is saved.

Therefore:

- **No new event submission while organization=false:** implemented and verified.
- **No central API traffic of any kind while organization=false:** partially implemented, with confirmed exceptions.
- **Normal business transactions continue while WhatsApp=false:** implemented and verified locally; no central HTTP call occurs in the relevant business route's event-intent write path.
- **Recall/stop of already accepted central messages:** not implemented or promised; the central platform owns those executions/provider delivery. Stopping local requests cannot retract them.

The product decision is whether disabling means a strict zero-central-traffic boundary or a send pause that permits read-only reconciliation/authorized administrative checks. The present code implements the latter. Do not silently change it without reviewing the requirement and reliability tradeoff.

## 10. Tests and evidence limits

### Retained existing results — not rerun in this review

| Evidence | Actual retained result | Scope |
|---|---|---|
| `/tmp/housing-whatsapp-final-results.xml` and matching log | **100 tests, 0 failures, 0 errors**, 80.862s; timestamp 16 Dec 2026 12:10:27 +05:30 | Full earlier backend suite against a separate localhost MongoDB with fictional data/mocked central responses |
| `/tmp/housing-whatsapp-final-targeted-results.xml` and matching log | **77 tests, 0 failures, 0 errors**, 31.544s; timestamp 16 Dec 2026 12:13:24 +05:30 | Existing/new WhatsApp regressions after final byte-identical replay normalization |
| `/tmp/housing-whatsapp-frontend-build.log` | TypeScript/Vite/PWA build completed; existing chunk/dynamic-import advisories | Build evidence from preceding implementation; no rebuild was needed/claimed in this review |

Relevant actual test functions:

| Coverage | Source/test names |
|---|---|
| Org/property/current-phone/mapping gates and retry recheck | `backend/tests/test_whatsapp.py:test_dispatch_rechecks_current_opt_in_and_mapping`, `test_retry_rechecks_property_after_transient_failure` |
| Configurable rent timings/stage switches, property inheritance, stable unsent key | `test_default_schedule_initiates_at_nine_ist_once` (four stages), `test_org_overrides_inherit_in_buildings_respect_type_and_reuse_key`, `test_live_type_switch_disables_a_queued_reminder` |
| Under-review deferral/current balance/paid suppression/confirmation switch | `test_scheduled_reminders_are_idempotent_and_rechecked`, `test_due_reminder_resumes_with_current_partial_balance_and_stops_after_payment`, `test_payment_confirmation_toggle_blocks_even_after_payment_is_saved` |
| Credential encryption, secret non-echo, wrong tenant/key, rotation/legacy behavior | `backend/tests/test_whatsapp_credentials.py:test_create_checks_client_code_and_stores_only_ciphertext`, `test_invalid_key_or_wrong_tenant_cannot_enable_org`, `test_edit_preserves_key_on_unrelated_save_disable_and_rotates_only_after_validation`, `test_legacy_environment_key_uses_existing_mapping_without_reentry` |
| Organization/history isolation, role restrictions, announcements and foreign property | `test_org_mapping_uniqueness_and_history_isolation`, `test_announcement_enforces_each_recipients_building`, `test_cross_org_invoice_scope_is_rejected` |
| All 16 actual producers/dynamic payloads, complete/partial payments | `backend/tests/test_whatsapp_completion.py:test_all_sixteen_real_business_producers_generate_valid_dynamic_payloads` (16 cases), `test_partial_then_full_payment_keeps_historical_confirmations_and_suppresses_paid_reminders` |
| Machine lookup isolation, revoke/expiry, no browser-key fallback | `test_lookup_isolation_and_revocation` (10 cases), `test_outbound_and_browser_credentials_cannot_read_business_api_and_role_cannot_rotate`, `test_owner_review_lookup_uses_original_owner_not_resident_and_claim_remains_read_only` |
| Discovery/schema constraints/assigned ID/consent roles | `test_verified_contract_snapshot_is_enforced_before_post`, `test_assigned_external_id_can_differ_from_client_code`, `test_recipient_directory_and_consent_audit_are_admin_only` |
| Accepted tracking after reset, uncertainty and exact retry | `test_tracking_after_mapping_unverified_and_expiry_with_lifecycle`, `test_long_retry_after_and_exact_encrypted_replay_after_lost_acceptance`, `test_changed_retry_payload_is_explicitly_uncertain_and_never_resent` |

### Fresh verification results

**15 checks passed** with in-memory collections/clients; no real database or central requests:

1. Global-off dispatcher returns before any storage/network use.
2. Organization=false suppresses with property=true.
3. Suspended organization suppresses.
4. Property=false suppresses.
5. Revoked consent suppresses.
6. Null organization status remains accepted: confirms strict-active gap.
7. Disabled due-today policy suppresses.
8. All five rent switches off does not disable `rent.invoice.updated`.
9. All five rent switches off does not disable `maintenance.status_changed`.
10. `require_super_admin` denies owner and tenant.
11. `require_owner` permits normal business operation when only WhatsApp is off.
12. Accepted tracking still runs for a disabled organization: confirms zero-traffic exception.
13. Authorized manual discovery still runs for a disabled organization/global-off setting through MockTransport: confirms configuration-read exception.
14. Two existing pure schema/format regression functions pass when called without their database fixtures.
15. Both available settings profiles still resolve live delivery=false.

Browser evidence: **10 screenshots**, **16 mapping selectors**, **32 local fixture GETs**, **0 application API writes**, **0 recorded JavaScript exceptions** in the successful capture sessions. Opening create/edit and changing an unsaved checkbox is UI verification only, not a backend-save acceptance test.

### Coverage gaps for the new requirements

The existing successful suites do not prove all new architecture requirements. In particular, they do not establish dedicated policy switches for the 11 missing cases; literal zero-traffic organization disablement; strict rejection of missing/null organization status; per-organization agreement timing; or assigned-ID entry in create/edit modals. The fresh checks demonstrate several of those differences rather than treating prior test success as blanket compliance.

No deployed credential, real current authorized catalog/OpenAPI, central UI configuration, provider sender approval, actual delivery/cost outcome, proxy logging policy or central HTTP-node binding was verified. Full database-backed tests were not rerun because that would write records/indexes, contrary to the chosen verification-only boundary.

## 11. Gaps and decisions for review before any changes

| Finding | Current classification | Smallest follow-up to consider, only after approval |
|---|---|---|
| Eleven events lack a dedicated Super Admin policy switch | **Partially implemented** overall; dedicated booleans **missing** | Extend the existing validated organization policy/UI and shared dispatcher checks to those events/categories; preserve mappings when a policy is off. Reuse the current service, do not add an engine. |
| Literal no-central-requests rule differs from current reconciliation/admin-read behavior | **Partially implemented** | Decide the disabled-state contract first. If zero traffic is mandatory, gate tracking and applicable explicit reads consistently and specify how/when reconciliation resumes; retain no-recall wording. |
| Agreement expiry offset is literal 30 days and not org configurable | **Partially implemented** | Add policy inputs to the existing agreement scheduling/eligibility logic, not a second scheduler or central timer. |
| Original create/edit modals lack assigned-ID field and full panel controls | **Partially implemented** | Decide whether the existing multi-step detail-page flow is acceptable; otherwise surface the same field/panel within or from create/edit without duplicating implementation. |
| Null/missing status treated as active-compatible legacy data | **Partially implemented** | Approve whether legacy allowance is intended; if strict active-only is required, review data/migration impact before changing it. |
| Organization-only portal/announcement messages can lack a property gate | **Partially implemented** relative to an every-message property interpretation | Explicitly approve org-only communication, or require attributable property scope; never choose an arbitrary property to satisfy a flag. |
| Master secret absent in available local profiles | **Missing provisioning**, encryption implementation present | Operations must supply the server secret through the established secret-management workflow. Do not print/store it in this report or send it to the central platform. |
| Real tenant/catalog/provider verification unavailable | **Implemented but not verified** | Use an assigned scoped key and approved OpenAPI for authorized read discovery/verification; live sends still require explicit end-to-end approval. |
| Consent evidence optional at backend | **Partially implemented** only if evidence is mandatory for every client | Agree whether backward compatibility is acceptable or all enablement calls must require source/reference. Do not equate phone matching with proof of consent. |

Owners cannot bypass the organization gate by enabling a property or opting an announcement into WhatsApp. The missing Super Admin announcement/category switch is a policy-control gap, not an owner ability to override organization=false. Configuration read/accepted tracking exceptions likewise do not authorize a new business event when organization=false.

## 12. Review outcome and preservation

The existing integration should be retained. It has the correct external-consumer boundary and substantial real flag/RBAC/reliability enforcement. **It should not be signed off as fully matching the requested flag-based architecture until the gaps above are reviewed.** Priority decisions are notification policy coverage, the precise disabled-state network contract, agreement scheduling, create/edit configuration placement and the legacy active-state exception.

Only this report and its screenshot assets were added. Existing source/configuration/test/docs files were preserved and checked against the start-of-review file hashes. No HousingApp backend or MongoDB server was started, no existing credential/mapping/flag was saved, no central platform/database was accessed, and no message was sent. The temporary server served only static build files and fictional JSON with writes blocked. Local temporary browser/server processes are shut down after capture.

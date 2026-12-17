# Hostel WhatsApp Integration Assessment

Assessment date: 16 December 2026. Scope: discovery, architecture, business analysis and implementation planning only.

## 1. Executive summary

HousingApp is branded PropertyHub and implements a multi-organization rental and resident management application, including hostel/PG properties and shared beds. It already contains a centralized WhatsApp API consumer. The correct next step is to validate and strengthen that implementation, agree on contracts with the central platform, and enable a controlled pilot. Building another WhatsApp integration from scratch would duplicate existing work.

The strongest initial opportunities are invoice notifications, configurable rent reminders, confirmed/partial payments with receipt numbers, payment claim review alerts and verification rejection updates. Booking holds, room assignments/transfers, move-out notices, maintenance, agreements and targeted announcements also have actual business records and existing event hooks. Parent notifications, formal admission approval/rejection, physical check-in, deposit refunds, visitor management and document-compliance reminders are not complete existing business capabilities.

The application respects the main ownership boundary: business state, schedules, recipient selection, credentials and an outbox stay local; templates, workflow execution, buttons and delivery stay central. Local event names are implemented, but their existence does **not** prove that central contracts or workflows exist. Every proposed mapping below requires discovery and platform-owner approval.

Production readiness is not established by this assessment. Principal blockers are the unverified versioned central API schema; incomplete tracking of execution/callback/correlation state; no service-to-service business lookup API for live button responses; incomplete consent evidence and opt-out synchronization; and recovery/configuration edge cases detailed in section 11. New encrypted credentials also assume the local organization Client Code is the assigned external tenant ID, which must be explicitly confirmed.

Only this assessment document was created. No application source, database, integration settings, templates or workflows were changed. No dependencies were installed and no messages or central API requests were sent.

## 2. Evidence, method and limits

Both DOCX references were read completely, including table contents:

- [External Integration Guide](WhatsApp_External_Integration_Guide%20%281%29.docx), sections 01–06: API boundary, nine endpoints, discovery, submission, idempotency, errors and onboarding. It calls itself a **partner-safe draft** and requires a versioned OpenAPI and optional callback specification.
- [Super Admin Template & Workflow Guide](WhatsApp_Super_Admin_Template_Workflow_Guide.docx), sections 01–06: application/tenant association, central template/workflow configuration, publication, event routing and testing. It explicitly says the application/tenant UI and default-routing enhancement requested on 9 December 2026 lacks a completion report. Treat those controls as intended behavior until verified in the deployed central UI.
- Local backend routes, Pydantic schemas, MongoDB writes/indexes, services, frontend route/API wiring, settings and relevant tests were inspected. `backend/app/models/__init__.py` is empty: there are no ORM entity classes to cite. Here, a “model” means a MongoDB collection plus its Pydantic request/response definitions and write logic.
- No running application or database was accessed. Database field availability means supported by code, **not** that production records are complete, clean or indexed as intended. No customer records, secrets, environment values or live recipient numbers were inspected.
- Existing tests were reviewed as evidence of intended coverage, not run: their fixtures call `connect_db()`, create indexes and insert/delete database records (`backend/tests/test_multitenancy.py:setup_db`, WhatsApp scenario fixtures). Running them would violate this task's no-database-modification constraint. README deployment/test claims were not independently reproduced.
- The working tree already had modifications to `backend/tests/test_whatsapp.py` and `backend/tests/test_whatsapp_credentials.py`, and the two untracked reference DOCX files. These were preserved. Findings describe the current working tree, including those tests, rather than a certified deployed revision.

### Evidence reference key

Paths in this key are relative to the repository root. Function names identify precise integration points even if line numbers move.

| Ref | File / functions | What it establishes |
|---|---|---|
| E01 | `backend/app/main.py:lifespan`, route registration; `backend/app/config/settings.py:Settings` | FastAPI API prefix, in-process workers, global delivery switch and configured HTTPS base URL |
| E02 | `backend/app/database/connection.py:_create_indexes`, `_create_whatsapp_indexes` | Actual MongoDB collection/index definitions, organization scoping, outbox and consent indexes |
| E03 | `backend/app/api/dependencies/auth.py:get_authenticated_user`, `require_owner`, `require_tenant`, `require_super_admin` | JWT authentication, account state, role gates, organization attachment |
| E04 | `backend/app/schemas/organization.py`; `backend/app/api/routes/super_admin.py:create_organization`, `update_organization` | Organization contact/configuration, WhatsApp entitlements and rent schedule settings |
| E05 | `backend/app/services/whatsapp_credentials.py:prepare_credential`, `validate_credential`, `resolve_credential`, `save_credential` | Encrypted credentials, legacy references, central status assumptions and external ID behavior |
| E06 | `backend/app/api/routes/whatsapp.py:configure_integration`, `verify_integration`, `configure_recipient`, `list_deliveries` | Mapping/discovery, schema compatibility checks, recipient enablement and owner delivery history |
| E07 | `backend/app/services/whatsapp_events.py:EVENT_FIELDS`, `intent`, `append_intents`, `enqueue`, `drain_intents`, `schedule_daily`, `schedule_ready_bookings` | Local event catalog, durable intent fan-out, deterministic keys and schedulers |
| E08 | `backend/app/services/whatsapp_payloads.py:rent_data`, `booking_data`, `occupancy_data`, `business_data`, `booking_ready` | Actual event fields, source joins and business suppression rules |
| E09 | `backend/app/services/whatsapp_delivery.py:delivery_context`, `property_context`, `recipient_phone`, `process_delivery`, `submit`, `track_delivery`, `run_whatsapp` | Eligibility, per-property switches, leasing, retries and polling |
| E10 | `backend/app/services/whatsapp_client.py:WhatsAppClient` | Actual central HTTP envelope, authentication and response parsing |
| E11 | `backend/app/api/routes/tenants.py:create_tenant`, `_create_assignment`, `set_tenant_portal_access`, `assign_onboarded_booking`, `vacate_tenant`; `backend/app/schemas/tenant.py` | Resident creation, account provisioning, allocations and vacating |
| E12 | `backend/app/api/routes/rent.py:create_single_invoice`, `generate_monthly_rent`, `update_invoice`, `send_rent_reminders`, `report_tenant_payment`, `verify_payment_claim`, `record_payment`, `get_invoice`; `backend/app/schemas/rent.py` | Invoice, claim and payment APIs |
| E13 | `backend/app/services/rent_payment_operations.py:apply_rent_payment`, `finish_rent_payment`, `recover_rent_payments` | Payment concurrency control, receipts, pending operations and confirmation intents |
| E14 | `backend/app/api/routes/bookings.py:request_room`, `review_request`, `owner_requests`, `RoomRequest`, `BookingAction`; `backend/app/services/booking_holds.py` | Public quoted booking requests, holds, confirm/release and expiry |
| E15 | `backend/app/api/routes/units.py:update_move_out_notice`; `backend/app/services/room_transfers.py:schedule_transfer`, `apply_transfer`, `cancel_transfer`, `transfer_intent`; `backend/app/services/unit_occupancy.py` | Move-out plans, scheduled transfer state machine and occupancy views |
| E16 | `backend/app/api/routes/maintenance.py:create_maintenance`, `update_maintenance`, `get_maintenance`, `MaintenanceCreate`, `MaintenanceUpdate` | Resident complaints, owner review and status transitions |
| E17 | `backend/app/api/routes/misc.py:create_agreement`, `list_agreements`, `AgreementCreate`, `create_announcement`, `AnnouncementCreate`, `announcement_router` | Agreements and announcement audiences |
| E18 | `backend/app/api/routes/misc.py:upload_document`, `_document_filter`, `_private_document_dir`, `preview_document`, `download_document`; `frontend/src/utils/pdfReceipt.ts:generateRentReceiptPDF` | Protected document access and client-generated receipts |
| E19 | `backend/app/api/routes/misc.py:notification_router`, `create_expense`, `tenant_dashboard`; `backend/app/api/routes/smtp.py:send_smtp_message`, `send_owner_bulk_email` | Existing in-app notifications, expenses, tenant dashboard and email |
| E20 | `frontend/src/App.tsx`, `frontend/src/api/client.ts`, `frontend/src/api/roomBookings.ts`, `frontend/package.json` | Actual frontend modules, routes, JWT client and dependencies |
| E21 | `frontend/src/pages/superadmin/OrganizationsPage.tsx:RentNotificationFields`; `frontend/src/components/properties/EditPropertyModal.tsx`; `frontend/src/pages/owner/Forms.tsx`, `AnnouncementsPage.tsx` | Existing organization reminder UI, property switches and announcement opt-in |
| E22 | `backend/tests/test_whatsapp.py`, `backend/tests/test_whatsapp_credentials.py`, booking/transfer/move-out/multitenancy tests | Existing automated scenarios; reviewed, not executed |

## 3. Existing architecture, modules and data relationships

### 3.1 Application architecture

The frontend is React + TypeScript, Vite, React Router and Axios; it includes React Query, React Hook Form, Zod, jsPDF and reporting components. `frontend/src/App.tsx` exposes separate super-admin, owner and tenant workspaces plus `/login` and the public `/book-room` route. The API client uses `/api/v1` by default, bearer JWTs and refresh logic. Package declarations establish intended dependencies, not runtime installation/version verification.

The backend is asynchronous FastAPI with Motor/PyMongo and Pydantic. Most business logic lives directly in route modules; focused services handle room inventory, transfers, payment operations and WhatsApp. Repository/storage directories contain empty initializers, not a fully implemented generic repository architecture. MongoDB references are usually stringified ObjectIds; `_id` itself is generally an ObjectId. WhatsApp integration `_id` is the string organization ID, and outbox `_id` is a deterministic SHA-256 string.

`lifespan()` starts `run_room_transfers()` and `run_whatsapp()` as asyncio tasks in each web process. There is no separate Celery/Redis queue or dedicated scheduler wired into these flows. Redis configuration and a dependency exist, but that is not evidence that Redis dispatches jobs. Monthly rent generation is an HTTP action; a platform UI setting with “cron” wording is not evidence of an implemented recurring invoice generator.

### 3.2 Verified module and collection inventory

| Business area | Verified implementation / UI | Data and relationships | Qualification |
|---|---|---|---|
| Organizations, owners, administration | E03–E05; superadmin Organizations, Owners, Dashboard, Settings, AuditLogs, SMTP pages | `organizations`: `name`, `organization_code`, `owner_user_id`, `contact_details`, `status`, `plan`, `settings`; `users`: `role`, `organization_id`, `full_name`, `phone`, `email`, account state; `audit_logs`, `platform_settings` | No branch entity. Use a `properties` record as the hostel/building boundary. No warden/parent/staff role enum. |
| Hostel/buildings | `api/routes/properties.py`; `schemas/property.py`; Properties and PropertyDetail pages | `properties.organization_id`, `owner_id`, `name`, address fields, `property_type`, `booking_contact_phone`, `whatsapp_enabled`, branding | `property_type` supports `hostel`, `pg`, `co_living` and other property types; do not assume every organization is a hostel. |
| Rooms and beds | `api/routes/units.py`; `schemas/unit.py`; `services/inventory_plan.py:inventory_records`; Units and floor planner | `units.property_id`, `organization_id`, `unit_number`, `floor_number`, `unit_type`, charges, `status`; shared beds add `room_group_id`, `room_number`, `bed_number`, `sharing_capacity` | A bed is its own unit document. `unit_label` is derived; current WhatsApp formatter uses `room_number / bed_number` when present. |
| Resident/student directory | E11; Tenants, TenantDetail, AddTenant pages | `tenants.organization_id`, `owner_id`, `full_name`, `phone`, `email`, `emergency_contact_name`, `emergency_contact_phone`, KYC fields, `user_id`, `has_portal_access` | Entity is `tenant`, not a student-specific admissions model. Emergency contact is not a verified parent or an opted-in recipient. |
| Portal accounts | E11; auth routes and TenantPortalDialogs | `tenants.user_id` → `users._id`; `portal_link_key`, login ID, password/account flags | Never transmit passwords, JWTs or permanent invitation secrets in events. Existing `portal.access_ready` sends login ID only. |
| Allocation and occupancy | E11, E15; tenant assignment and RoomTransfer dialogs | `tenant_assignments.tenant_id`, `unit_id`, `property_id`, `organization_id`, `is_active`, `joining_date`, charges, `rent_due_day`, optional `planned_vacate_date`, `vacated_date`, `room_transfer` | Assignment is not proof of actual arrival/check-in. Transfer creates a new assignment and retires the old one. |
| Public bookings | E14; BookRoom and RoomRequests pages | `room_bookings`: applicant contact, `organization_id`, `owner_id`, `property_id`, `unit_id`, `move_in_date`, quoted charges, `status`, `hold_until`, optional `onboarded_tenant_id`; unit `booking_hold` | Actions are `confirm` and `release`. Expiry can be derived while persisted status stays pending/confirmed. Do not invent rejected/cancelled status values. |
| Fees/rent/invoices | E12; Rent, GenerateRent, InvoiceDetail pages | `rent_invoices`: scope IDs, `invoice_number`, `billing_month`, `due_date`, `rent_amount`, `maintenance_amount`, `utility_amount`, `other_charges`, `discount`, `total_amount`, `paid_amount`, `pending_amount`, `status` | Rent/charges supported; no academic fee semester or fee-plan model. Unique invoice index is org + unit + billing month. |
| Payments and verification | E12–E13; PaymentSheet, Payments, TenantPayments | `payments`: scope IDs, `invoice_id`, `receipt_number`, `amount`, `billing_month`, `payment_method`, `payment_date`, `transaction_reference`; invoice `claimed_payment`, `payment_claimed`, `pending_rent_payments` | Resident report is a claim, not payment confirmation. Receipt is generated after owner recording/approval. No verified payment gateway callback flow. |
| Complaints/maintenance | E16; owner Maintenance and tenant TenantMaintenance | `maintenance_requests`: `request_number`, `tenant_id`, scope IDs, category/title/description/priority, `status`, notes, `assigned_to`, `resolved_at` | Owner-created requests have no tenant recipient by default. `assigned_to` is not a verified staff phone relationship. |
| Agreements | E17; owner Agreements and TenantAgreement | `rental_agreements`: tenant/property/unit/org IDs, `agreement_number`, `start_date`, `end_date`, rent, deposit, notice period, `document_path`, `status` | Create/list supported; no explicit renewal/signing/termination state machine verified. |
| Documents | E18; owner Documents and TenantDocuments | `documents`: entity linkage, tenant/uploader/org, storage metadata; protected preview/download | Upload/list/download exists. No required-document checklist, submission deadline or verified KYC approval workflow. |
| Announcements | E17; owner Announcements, in-app tenant feed | `announcements`: organization/owner, `title`, `message`, `target`, optional `property_id`/`tenant_id`, `send_whatsapp` | Existing audiences are all/building/tenant; arbitrary target string accepted, so validate before rollout. No emergency acknowledgement/escalation model. |
| Expenses/reports/dashboard | E19; Expenses, Reports, owner/tenant dashboards | `expenses` amount/date/category/property; invoice/payment aggregates, occupancy | Internal operational information, not inherently a resident notification. No payee contact model verified. |
| Existing communication | E19–E21; shared Notifications, SMTP pages and manual links | `notifications` with user/tenant/org targeting and read state; SMTP configuration/email logs; `whatsapp_*` collections | In-app notifications and SMTP are reusable channels. `wa.me` links open a user's WhatsApp client; they are not central delivery evidence. |

### 3.3 Roles, isolation and recipients

`UserRole` contains only `super_admin`, `owner`, `tenant` (`backend/app/models/enums.py`). Super admins configure organization mappings/recipients. Owners operate their organization and view organization-scoped delivery history. Tenants operate their linked resident records. `require_owner()` blocks writes for suspended/inactive organizations; dispatcher separately checks organization status. Some read routes obtain records by ID before checking role ownership or join related collections without repeating organization filters. Do not expose those routes to a central service credential unchanged.

Recipient sources are:

- **Resident:** `tenants.phone`, scoped by `organization_id`; linked resident must match the source business record. `users.phone` on the tenant portal account is not the dispatcher's authoritative resident phone.
- **Owner:** `users.phone`, role owner and active; normally `organizations.owner_user_id`, or `room_bookings.owner_id` for booking alerts. The dispatcher has a narrowly scoped legacy primary-owner exception for missing user organization IDs.
- **Applicant:** `room_bookings.phone`, addressed using the booking ID. Applicant and subsequently onboarded tenant are separate consent identities today.
- **Administrator contact returned to a customer:** `properties.booking_contact_phone` or `organizations.contact_details.phone` are available candidates, but require a deliberate publication policy and payload/API mapping. They are not existing WhatsApp event fields.
- **Emergency contact:** `tenants.emergency_contact_phone` exists, but no verified relationship, messaging preference, recipient role or consent record exists for parents. Do not automatically use it.

`normalize_phone()` accepts formatted numbers and defaults a bare 10-digit number to country code 91. This is a local assumption, not country verification. Current opt-in requires `whatsapp_recipients` matching organization, role, recipient ID and normalized **current phone**, with `enabled=true`. A changed phone blocks dispatch until re-enabled. Matching a phone is not proof of an OTP verification or actual consent: the API accepts a super-admin assertion.

## 4. Automation opportunity and use case matrix

All rows inherit **G**, the common send gate: global delivery enabled; active organization with `settings.feature_whatsapp=true`; relevant property `whatsapp_enabled=true` when property-scoped; valid same-organization source/relationships; current matching opted-in phone; verified integration mapping; compatible discovered contract; current business eligibility. Unassigned portal/announcement events can bypass a property switch because they have no property; decide whether this is acceptable (section 12).

Feasibility describes **local support**, never central production readiness: **Ready** = existing producer and payload; **Minor changes** = existing business data but needs hook/policy/contract changes; **New functionality** = business or security capability absent. Every row still depends on central approval and the shared reliability gates. Event names are proposed central names; those already present locally are labeled L. Contract IDs C01–C20 are defined in section 5. Buttons are proposed labels, not locally stored IDs.

### 4.1 Complete matrix

| ID | Module | Use case | Trigger | Code reference | Recipient | Recipient source | Event name | Available data | Required data / change | Trigger type | Eligibility beyond G | Central template purpose | Buttons | Integration feasibility | Priority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| U01 | Rent | Invoice issued | Single invoice insert or monthly batch with notify enabled | E12 `create_single_invoice`, `generate_monthly_rent`; E08 `rent_data` | Resident | `tenants.phone` via invoice `tenant_id` | L `rent.invoice.updated`, C05 | Invoice IDs/number/month/due/balance, scope | None for base; no payment URL | Immediate | Positive unpaid balance; no claim; issuance/reminder coalescing | New invoice and due balance | View Fee Details; Payment Options | Ready | High |
| U02 | Rent | Invoice revision | Due date or pending amount changes | E12 `update_invoice`; E08 `rent_data` | Resident | `tenants.phone` | L `rent.invoice.updated`, C05 | Updated due/balance; `change=revised` | None for base | Immediate | Revision still current; prior accepted invoice/reminder; not waived/under review | Correct previously communicated billing | View Fee Details; Contact Admin | Ready | High |
| U03 | Rent | Upcoming fee reminder | Configured days before invoice due date at configured time | E07 `schedule_daily`, `scheduled_reminder_time` | Resident | `tenants.phone` | L `rent.reminder.upcoming`, C01 | Invoice number/month/due/pending | None for base | Scheduled | Eligible unpaid invoice; current due date; enabled stage | Upcoming rent | View Fee Details; Payment Options; Contact Admin | Ready | High |
| U04 | Rent | Fee due today | Due date at configured stage time | E07 `schedule_daily` | Resident | `tenants.phone` | L `rent.reminder.due_today`, C02 | Same as U03 | None for base | Scheduled | Same as U03; today matches due date | Due-today reminder | View Fee Details; Payment Options | Ready | High |
| U05 | Rent | Overdue reminder | Configured days after due date | E07 `schedule_daily` | Resident | `tenants.phone` | L `rent.reminder.overdue`, C03 | Same as U03 | None for base | Scheduled | Positive pending balance; eligible status; not under review | Overdue balance | Check Balance; Contact Admin | Ready | High |
| U06 | Rent | Payment follow-up | Configured follow-up offset | E07 `schedule_daily` | Resident | `tenants.phone` | L `rent.reminder.follow_up`, C04 | Same as U03 | None for base | Scheduled | Follow-up stage enabled; no overlapping recent notice | Outstanding payment follow-up | Check Balance; Payment Options | Ready | High |
| U07 | Rent | Owner-requested reminder | Owner submits `/rent/remind` | E12 `send_rent_reminders` | Resident | `tenants.phone` | L `rent.reminder.follow_up`, C04 | Current invoice fields; stage `owner_follow_up` | UI must distinguish queued/in-app count from delivered | Manual | One logical key per invoice/day; automatic reminder today/recent sends can suppress | Central standard reminder; local custom_message stays in-app | View Fee Details; Contact Admin | Ready | High |
| U08 | Payments | Full payment confirmation / receipt available | Payment recorded or approved claim completed | E12 `record_payment`, `verify_payment_claim`; E13 `finish_rent_payment` | Resident | `tenants.phone` via invoice | L `rent.payment.confirmed`, C06 | Payment ID, amount, receipt number, billing month, post-payment balance | Secured API if actual PDF requested | Immediate | Durable payment exists and matches invoice/tenant/unit; confirmation enabled | Payment recorded with receipt number | Get Receipt; Check Balance | Ready | High |
| U09 | Payments | Partial payment confirmation | Same payment pipeline, remaining balance greater than zero | E13 `apply_rent_payment`, `finish_rent_payment` | Resident | `tenants.phone` | L `rent.payment.confirmed`, C06 | Paid amount and pending snapshot | No separate event required | Immediate | Actual recorded partial payment; never from claim alone | Amount received and remaining balance | Check Balance; Get Receipt | Ready | High |
| U10 | Payments | Claim needs owner verification | Resident reports a payment | E12 `report_tenant_payment` | Primary owner | `users.phone` via `organizations.owner_user_id` | L `rent.payment.review_required`, C07 | Claim amount/time; resident name; invoice details | No bank proof content required | Immediate | Matching claim remains pending; invoice under_review | Review pending claim in authenticated portal | View Fee Details; Contact Admin | Ready | High |
| U11 | Payments | Payment not verified | Owner rejects current claim | E12 `verify_payment_claim` | Resident | `tenants.phone` | L `rent.payment.not_verified`, C08 | Rejection reason, report/rejection time, current invoice | Approve customer-safe reason wording | Immediate | Same claim and rejection still current | Verification outcome and next step | View Fee Details; Contact Admin | Ready | High |
| U12 | Booking | New room request | Public request creates booking/hold | E14 `request_room` | Booking owner | `users.phone` via `room_bookings.owner_id` | L `booking.action_required`, C09 | Applicant name, requested date, hold end, scope | Applicant consent is separate from owner consent | Immediate | Pending booking and active hold | New booking action required | View Booking Details; Contact Admin | Ready | Medium |
| U13 | Booking | Request acknowledgement | Successful room request insert | E14 `request_room` | Applicant | `room_bookings.phone` | Proposed `booking.request_received`, C17 | Booking ID, move-in date, pending status, hold end | New applicant intent + early opt-in capture | Immediate | Request persisted; active matching hold | Request received, not confirmed | View Booking Details | Minor changes | Medium |
| U14 | Booking | Confirmation | Owner confirms held request | E14 `review_request` | Applicant | `room_bookings.phone` | L `booking.status_changed`, C10 | Confirmed status, move-in date, hold end | Applicant consent capture UI | Immediate | Confirmed and hold current/unexpired | Booking hold accepted; onboarding still separate | View Booking Details; Contact Admin | Ready | High |
| U15 | Booking | Released / cancelled hold | Owner release action | E14 `review_request` | Applicant | `room_bookings.phone` | L `booking.status_changed`, C10 | `status=released`, date, hold end | Do not call it admission rejection | Immediate | Existing producer only adds notice when released before expiry | Booking hold released | View Booking Details; Contact Admin | Ready | Medium |
| U16 | Booking | Hold expiry | `when=hold_until` for matching hold version | E14 request/confirm intents; E08 `booking_data` | Applicant | `room_bookings.phone` | L `booking.status_changed`, C10 | Derived expired status and hold end | Optional configurable pre-expiry warning is future | Scheduled | Persisted pending/confirmed, same expired hold, not assigned/released | Hold expired; recheck availability | Contact Admin | Ready | Medium |
| U17 | Booking/occupancy | Deferred onboarding now assignable | Confirmed onboarded request becomes available | E07 `schedule_ready_bookings`; E08 `booking_ready` | Booking owner | `users.phone` via booking `owner_id` | L `booking.action_required`, C09 | Applicant, onboarded tenant, scope, dates | Clear deferred flag lifecycle/operational monitoring | Scheduled | Active own hold, vacancy, matching charges; no conflicting assignment/transfer | Complete deferred room allocation | View Booking Details | Ready | Medium |
| U18 | Residents | Plain registration confirmation | New tenant profile without assignment or portal | E11 `create_tenant` | Resident | `tenants.phone` | Proposed `resident.registered`, C18 | Resident ID/name, organization | Add intent; no current generic registration event | Immediate | New persisted profile; suppress if combined onboarding notice covers it | Registration acknowledged | Contact Admin | Minor changes | Medium |
| U19 | Portal/onboarding | Portal ready / combined welcome and allocation | New portal account alone or with assignment | E11 `create_tenant`, `set_tenant_portal_access`, `_create_assignment` | Resident | `tenants.phone` | L `portal.access_ready`, C12 | Tenant ID, login email; assignment/join date if applicable | Approved safe portal URL if required; no password | Immediate | Current active linked tenant account; no duplicate allocation event on combined flow | Login available; room welcome if context supplied | Contact Admin | Ready | High |
| U20 | Occupancy | Room/bed allocation | Assignment insert without new portal account | E11 `_create_assignment` | Resident | `tenants.phone` | L `occupancy.updated`, C11 | Assignment/joining date; room/bed display | No physical check-in data | Immediate | Assignment active | Room/bed allocated | View Room Details; Contact Admin | Ready | High |
| U21 | Occupancy | Transfer scheduled | Future transfer reserved and scheduled | E15 `schedule_transfer`, `transfer_intent` | Resident | `tenants.phone` | L `occupancy.updated`, C11 | Transfer ID/effective date; destination and origin IDs | Origin display labels need extra joins if shown | Immediate | Same transfer still scheduled; applicable source/destination property enabled | Planned room transfer | View Room Details; Contact Admin | Ready | Medium |
| U22 | Occupancy | Transfer completed | Worker completes assignment switch | E15 `apply_transfer` | Resident | `tenants.phone` | L `occupancy.updated`, C11 | Same transfer ID/date and scope; completed state | New assignment ID needs contract extension if exposed | Immediate from worker | Same transfer completed; source/destination valid | New room now allocated | View Room Details; Contact Admin | Ready | Medium |
| U23 | Occupancy | Transfer cancellation | Cancellation state completes | E15 `cancel_transfer`, `_finish_cancellation`; E08 `occupancy_data` | Resident | `tenants.phone` | L `occupancy.updated`, C11 | Transfer ID and effective date | None for base | Immediate | Same cancelled transfer; prior scheduled notice accepted | Previously notified transfer cancelled | Contact Admin | Ready | Medium |
| U24 | Occupancy | Move-out notice set/revised/cleared | Owner saves move-out plan | E15 `update_move_out_notice` | Resident | `tenants.phone` | L `occupancy.updated`, C11 | `planned_vacate_date` and assignment | Null clearing payload needs schema resolution | Immediate | Active assignment; plan still current | Move-out date update / cleared notice | View Room Details; Contact Admin | Ready, with contract gap | Medium |
| U25 | Occupancy | Vacating reminder | Configurable days before planned date | E15 planned date source; E07 scheduler extension | Resident | `tenants.phone` | Proposed `occupancy.vacate_reminder`, C19 | Active assignment, planned date | New policy, scheduler, producer and stale-plan validation | Scheduled | Still active; same planned date; no superseding transfer | Upcoming departure checklist | Contact Admin | Minor changes | Medium |
| U26 | Occupancy | Checkout recorded | Owner vacates resident | E11 `vacate_tenant` | Resident | `tenants.phone` | L `occupancy.updated`, C11 | Inactive assignment, actual recorded `vacated_date` | No deposit settlement state | Immediate | Same recorded vacate date; no open transfer | Occupancy ended | Contact Admin | Ready | Medium |
| U27 | Maintenance | New complaint alert to owner | Tenant creates issue | E16 `create_maintenance` | Primary owner | `users.phone` via organization | L `maintenance.review_required`, C13 | Request number/category/priority/status | None for base; exclude photos/sensitive narrative | Immediate | Resident-linked open request | Review new maintenance issue | Check Issue Status | Ready | Medium |
| U28 | Maintenance | Complaint acknowledgement to resident | Resident complaint persists | E16 `create_maintenance` | Resident | `tenants.phone` | Proposed `maintenance.request_received`, C20 | Same request fields | Additional resident intent; C20 catalog/payload registration | Immediate | Persisted own issue; preferably allow acknowledgement after rapid status change | Complaint reference acknowledged | Check Issue Status; Contact Admin | Minor changes | Medium |
| U29 | Maintenance | Progress / hold / rejection update | Owner changes status away from open | E16 `update_maintenance`; E08 `business_data` | Resident | `tenants.phone` via request | L `maintenance.status_changed`, C14 | Request number, category, priority, current status | Resolution explanation/date optional extension | Immediate | Status matches queued transition; tenant linked | Issue progress or outcome | Check Issue Status; Contact Admin | Ready | Medium |
| U30 | Maintenance | Resolved / closed | Owner sets resolved or closed | E16 `update_maintenance` | Resident | `tenants.phone` | L `maintenance.status_changed`, C14 | Same as U29; `resolved_at` stored but not mapped | No closure confirmation interaction yet | Immediate | Current status; closed suppressed if resolved notice already accepted | Resolution notification | Check Issue Status; Contact Admin | Ready | Medium |
| U31 | Agreements | Agreement created | Agreement insert | E17 `create_agreement` | Resident | `tenants.phone` | L `agreement.updated`, C15 | Agreement number/start/end/status, scope | Protected document retrieval if needed | Immediate | Active/expiring agreement, valid related records | Agreement reference and term | View Agreement; Contact Admin | Ready | Medium |
| U32 | Agreements | Agreement ending soon | Current scheduler finds end date 30 days ahead | E07 `schedule_daily`; E08 `business_data` | Resident and primary owner, separate sends | `tenants.phone`; `users.phone` via org | L `agreement.updated`, C15 | Agreement dates/status and scope | Replace hardcoded 30 days with configurable policy | Scheduled | Active/expiring; unchanged end; no qualifying successor agreement | Expiry notice / renewal discussion | View Agreement; Contact Admin | Minor changes for configurable schedule | Medium |
| U33 | Announcements | Important notices/general or emergency text | Owner publishes with `send_whatsapp=true` | E17 `create_announcement`; E07 `announcement_recipients` | Targeted residents | `tenants.phone`; building active assignments | L `announcement.published`, C16 | Title/message/target and optional room scope | Audience validation, opt-in and volume controls; emergency guarantees absent | Manual publication | Original audience still applicable; current eligible recipient/property | Approved notice content in central design | Contact Admin | Ready for general notices | Medium |
| U34 | Rent/account | Current outstanding balance interaction | Customer selects Check Balance on an earlier event | E12 invoice/payment reads; E19 dashboard | Original authorized recipient | Existing central execution recipient bound to local tenant | No extra push event; live API interaction | Pending amounts per scoped invoice, derived sum | New secured business lookup API; current values may differ from payload | Interactive | Authenticate platform; authorize tenant + resource; current consent | Central response template for balance | Central response branch | New security functionality | High for phase 2 |
| U35 | Payments | Receipt retrieval interaction | Customer selects Get Receipt | E13 payments; E18 client PDF/protected docs | Payment's resident | Bound execution recipient and payment tenant | No extra push event; live API interaction | Payment/receipt fields; client PDF generator | Server receipt rendering or authorized portal handoff | Interactive | Payment belongs to scoped resident; disclose only allowed fields | Receipt detail or secure access response | Central response branch | New API/rendering functionality | Medium |

U08 covers receipt availability as a receipt **number**, not a downloadable link. U09 and U34 cover partial/outstanding balances without inventing a separate fee subsystem. U15 describes the actual release action, not an unsupported admission rejection process. U33 permits an urgent announcement as authored content; reliable emergency escalation is a separate future capability.

### 4.2 Candidates excluded from the implementable event catalog

| Candidate | Verified evidence and missing capability | Recommendation |
|---|---|---|
| Formal admission application approval/rejection | Directory onboarding and booking confirm/release exist; no admission status/decision/reason entity | Future enhancement; define model and states before event names |
| Physical check-in / arrival | `joining_date` and assignments exist; no arrival timestamp/operator confirmation | Future enhancement; do not label allocation as verified arrival |
| Parent/guardian communication | Emergency contact name/phone exists; no parent role, verified relationship or consent | Future enhancement with separate recipient model and permission |
| Deposit paid/refunded/deducted | Unit/assignment/agreement `security_deposit` is a contractual amount; no deposit transaction or refund ledger | Future enhancement; never claim received/refunded from configured amount |
| Required document submission reminders / KYC rejection | Uploads and ID fields exist; no required checklist, due date or verification state | Future compliance workflow first; current uploads alone do not prove missing documents |
| Hostel rules welcome pack | Property description/announcements exist; no versioned rules or acknowledgement | Use an approved general welcome with existing fields; rules document requires explicit source/configuration |
| Visitor arrival/approval | No visitor model/routes found | Future enhancement, low priority |
| Maintenance staff assignment alerts | `assigned_to` string exists; no verified staff role/contact link | Define staff identity/phone/consent before notifications |
| Agreement renewal signed/approved | Create/list and successor detection exist; no renewal/signature lifecycle | Existing new agreement can emit U31; add distinct renewal event only after business lifecycle exists |
| Automatic recurring invoice generation | Manual batch generation exists; UI cron settings are not an execution job | Separate business scheduling project; reuse U01 once actual invoice persists |
| Payment link / gateway result | Payment method/claim/reference exist; frontend contains placeholder UPI/QR instructions | New organization-scoped verified payment configuration/provider integration; never reuse placeholders |
| Expense/vendor or occupancy digest | Expense and reporting aggregates exist; no payee contacts or digest subscription policy | Optional phase 3 owner digest; agree fields, recipients and frequency before a contract |
| Emergency delivery guarantee / acknowledgement escalation | Announcements and delivery status exist, but no acknowledgement or escalation plan | Do not rely on WhatsApp alone; separate multi-channel operational capability |

## 5. Recommended centralized event contracts

### 5.1 Contract conventions and provenance

These are **proposals for review**, not statements about central provisioning. C01–C16 correspond to local `EVENT_FIELDS` keys; C17–C20 require local implementation. A local name may map to a different authorized central name through `whatsapp_integrations.events`. Freeze agreed names and schemas before configuring central templates/workflows; discover through `GET /events?external_tenant_id=...`. Never guess unpublished event names or copy template/workflow/button IDs into HousingApp.

Every event uses the guide's illustrative envelope:

| Envelope field | Type | Source / meaning |
|---|---|---|
| `external_tenant_id` | string | Assigned central ID in `whatsapp_integrations.external_tenant_id`; never derive from a resident ID. New encrypted onboarding currently uses `organizations.organization_code`, requiring central confirmation. |
| `event` | string | Authorized central name from the local-to-central mapping |
| `recipient` | string, E.164 | Current eligible phone resolved from the role-specific source in section 3.3 |
| `data` | object | Contract-specific fields below; no message design instructions or credentials |

All field IDs are serialized strings. Dates are `YYYY-MM-DD`; `billing_month` is currently stored as `YYYY-MM`, not the guide's human-readable sample month. Datetime strings use ISO 8601 with timezone; `hold_until` is normalized by `hold_version()`. Amounts are finite JSON numbers in the application's assumed money unit; the application does not supply an explicit event currency. Confirm currency policy (e.g. INR) centrally or extend the contract with an authoritative organization currency setting. Do not add a fabricated currency field to the existing payload.

Provenance notation: **A** = directly available persisted field; **D** = serialization/derivation/join from actual records; **N** = requires new implementation. “Required” below means proposed business contract requirement; `EVENT_FIELDS` is an advisory compatibility table, not a full runtime JSON Schema validator. Missing legacy source data must block/quarantine the event, not be filled with invented values.

**S — required scope/display fields for C01–C11 and C13–C15, plus C17/C19/C20:**

| Field | Type | Provenance and actual source |
|---|---|---|
| `organization_id` | string | D: source `organization_id`, validated against `organizations._id` |
| `organization_name` | string | A/D: joined `organizations.name` |
| `property_id` | string | A/D: source/context property, validated with `units.property_id` where appropriate |
| `property_name` | string | A/D: joined `properties.name` |
| `unit_id` | string | A/D: source/context unit; transfer events use destination unit |
| `unit_label` | string | D: `units.unit_number`, or `room_number + ' / ' + bed_number` |

**S0 — organization-only required scope for C12/C16/C18:** `organization_id`, `organization_name` as above. Property/unit IDs and display fields are conditional when an applicable assignment/booking exists. The current dispatcher emits `property_id:null` and `unit_id:null` for some unassigned portal/announcement events; that is an observed schema mismatch risk, **not** a proposed required value. Agree omission versus nullable optional fields and adjust the adapter before enforcing a string-only schema. Central templates must branch on actual context presence.

**I — invoice fields (all required where I is referenced):**

| Field | Type | Provenance/source |
|---|---|---|
| `invoice_id` | string | D: `str(rent_invoices._id)` |
| `invoice_number` | string | A: `rent_invoices.invoice_number` |
| `billing_month` | string (`YYYY-MM`) | A: `rent_invoices.billing_month` |
| `due_date` | string (date) | A: `rent_invoices.due_date` |
| `pending_amount` | number | A: `rent_invoices.pending_amount`; C06 instead snapshots result in intent context |

Scope is not an authorization grant. Central live lookups must independently verify every supplied organization, tenant and entity relationship.

### 5.2 Event definitions, recipients and behavior

Each row defines its complete required set by combining S/S0/I with the explicitly listed fields. Optional fields are not implicitly available outside the stated cases. Section 5.3 provides one envelope per event and additional samples for distinct implemented lifecycle variants.

| Contract / event | Purpose and use cases | Required fields with type/source | Optional/conditional fields | Recipient and business eligibility | Stable logical identity | Central template / workflow behavior |
|---|---|---|---|---|---|---|
| C01 `rent.reminder.upcoming` | U03 upcoming fees | S + I | None currently | Invoice tenant; positive pending, eligible status, no claim, configured pre-due day/time | Invoice + stage + due_date + recipient | Upcoming template; fee snapshot, options, admin; live balance via secured lookup |
| C02 `rent.reminder.due_today` | U04 due date | S + I | None currently | Same as C01 on due day | Invoice + due_today + due_date + recipient | Due-today template; same central branches |
| C03 `rent.reminder.overdue` | U05 overdue | S + I | None currently | Same as C01 at configured post-due offset; date-based even if persisted status remains pending | Invoice + overdue + due_date + recipient | Overdue template; latest balance/contact |
| C04 `rent.reminder.follow_up` | U06/U07 automated/manual follow-up | S + I | No custom message or local stage currently exported | Invoice tenant; same eligibility, coalescing; manual respects follow_up switch | Automated: invoice + follow_up + due_date; manual: invoice + owner_follow_up + IST date | Central reminder content; distinguish manual origin only if an approved new field is added |
| C05 `rent.invoice.updated` | U01/U02 issue/revision | S + I; `change`: string D from stage (`issued`/`revised`) | None currently | Invoice tenant; current change, no waived/claim state; revised notice requires prior acceptance | Invoice + issued, or persisted revision UUID + recipient | Branch on change; one invoice template or two central templates; show revised current values |
| C06 `rent.payment.confirmed` | U08/U09 recorded full/partial payment | S; `invoice_id`: string D invoice ID; `payment_id`: string D payment `_id`; `billing_month`: string A `payments.billing_month`; `amount`: number A `payments.amount`; `receipt_number`: string A `payments.receipt_number`; `pending_amount`: number A/D intent `context.pending_amount` from committed operation result | `invoice_number`, `payment_date`, `payment_method` exist in DB but are **not currently exported** | Invoice tenant; matching durable payment; enabled confirmation; never pending claim | Invoice + payment_id + confirmed + recipient | Branch `pending_amount>0` for partial; receipt number; live receipt/balance branches; snapshot is balance immediately after that payment |
| C07 `rent.payment.review_required` | U10 alert owner | S + I; `resident_name`: string A joined `tenants.full_name`; `amount`: number A `claimed_payment.amount`; `reported_at`: datetime string A `claimed_payment.reported_at` | Proof/reference exist but not exported | Primary owner; same claim still pending and invoice under_review | Invoice + reported + reported_at + owner | Owner review template; authenticated portal review; buttons must not auto-approve payments |
| C08 `rent.payment.not_verified` | U11 rejection | S + I; `reason`: string A `claimed_payment.rejection_reason`; `reported_at`: datetime string A claim time; `rejected_at`: datetime string A rejection time | None currently | Invoice tenant; same current rejected claim and rejection time | Invoice + rejected + reported_at + tenant | Customer-safe rejection template; contact/current invoice branches |
| C09 `booking.action_required` | U12/U17 owner action | S; `booking_id`: string D booking ID; `status`: string D stage (`pending`/`ready_to_assign`); `applicant_name`: string A booking `full_name`; `move_in_date`: date string A booking; `hold_until`: datetime string D booking hold time | `onboarded_tenant_id`: string A booking when present | Booking owner; pending active hold or full `booking_ready()` checks for deferred assignment | Booking + pending/version pending, or ready_to_assign/version ready + owner | Central owner template branches on status; live detail API/portal; no WhatsApp confirm/release write action proposed |
| C10 `booking.status_changed` | U14/U15/U16 applicant status | S; `booking_id`: string D booking ID; `status`: string D (`confirmed`, `released`, `expired`); `move_in_date`: date string A booking; `hold_until`: datetime string D booking | `onboarded_tenant_id`: string A if present | Applicant consent keyed to booking; stage still valid; expiry must match hold version | Booking + status + confirmed/released constant or expiry hold timestamp + applicant | Central per-status templates/branches; expired is derived, not a DB status mutation |
| C11 `occupancy.updated` | U20–U26 allocation/transfers/departure | S; `assignment_id`: string D **source** assignment ID; `change`: string D stage | `joining_date`: date A assignment on assigned; `booking_id`: string A/D assignment intent when valid; transfer: `transfer_id` string A `room_transfer.id`, `effective_date` date A transfer, `source_property_id`/`source_unit_id` strings A source assignment; move-out: `planned_vacate_date` date or null on clear; vacated: `vacated_date` date A assignment | Tenant; stage-specific active/inactive/transfer checks; cancellation only after prior scheduled acceptance | Assignment + change + assignment constant / transfer ID / persisted plan-change UUID / vacated date + tenant | Central switch on change. Transfer S represents destination, source IDs origin; cleared plan must not print null. Allocation is not physical arrival. |
| C12 `portal.access_ready` | U19 new account / combined onboarding | S0; `tenant_id`: string D resident ID; `login_id`: string A joined `users.email` | Conditional S display/IDs; `assignment_id` string and `joining_date` date for assignment source. Existing producer may emit `booking_id:null` on C11, but C12 does not currently return it. | Resident; active linked tenant account with matching account ID version; active assignment where supplied | Source tenant/assignment + ready + created portal user ID + tenant | Central welcome; allocation details only when supplied; never include temporary passwords, JWTs or invitation tokens |
| C13 `maintenance.review_required` | U27 owner complaint alert | S; `request_id`: string D maintenance `_id`; `request_number`, `priority`, `category`, `status`: strings A same collection | Title/description/photos/assigned_to exist but not mapped | Primary owner; request has tenant and remains open | Request + opened/version opened + owner | Owner issue alert; reference/category/priority and status branch |
| C14 `maintenance.status_changed` | U29/U30 progress and resolution | S; same request fields as C13 | `resolved_at`, customer-safe notes would require mapping extension | Request tenant; latest status matches intent; closed may be coalesced with prior resolved | Request + status_changed + persisted transition UUID + tenant | Central status/resolve templates; latest lookup on click; no unsupported staff phone |
| C15 `agreement.updated` | U31/U32 new/expiring agreement | S; `agreement_id`: string D agreement ID; `agreement_number`, `start_date`, `end_date`, `status`: strings A agreement (date formats for dates); `change`: string D `issued`/`ending_soon` | Document path exists but must not be sent as public URL | Tenant on issued; tenant and primary owner on ending_soon; active/expiring, current term, no qualifying successor for reminder | Agreement + issued/version issued or ending_soon/version end_date + role/recipient | Central issued/expiry templates; protected agreement access; owner and resident tone may need approved role field or separate mapping extension |
| C16 `announcement.published` | U33 targeted notice | S0; `announcement_id`: string D ID; `title`, `message`, `target`: strings A announcement | Conditional S assignment context | All/building/single tenant audiences; current consent and active account; assignment eligibility rechecked | Announcement + published + role/recipient; property context does not create a new logical notification | Central approved notice template wrapping authorized business content; limit length/category and volume centrally; no local template designer |
| C17 `booking.request_received` | U13 applicant acknowledgement | S; `booking_id`, `status`, `move_in_date`, `hold_until`: strings A/D same as C10; N producer/catalog/mapping | None proposed | Applicant with opt-in captured before dispatch; persisted pending active booking | Booking + request_received + created request identity + applicant | Central acknowledgement distinct from confirmation; view booking branch |
| C18 `resident.registered` | U18 plain directory registration | S0; `tenant_id`: string D resident ID; `resident_name`: string A `tenants.full_name`; N producer/catalog/mapping | No assignment or login implied | Resident current consent; newly created plain profile; coalesce with portal/allocation notices | Resident + registered + creation identity + resident | Central registration template; no admission or physical check-in claim |
| C19 `occupancy.vacate_reminder` | U25 departure reminder | S; `assignment_id`: string D assignment ID; `planned_vacate_date`: date string A assignment; N scheduler/policy/catalog | No refund amount or settlement state | Active resident assignment; same planned date; no conflicting/superseding transfer; configured offset/time | Assignment + planned date + policy rule + resident | Central departure checklist and admin branch; no deposit settlement promise |
| C20 `maintenance.request_received` | U28 resident acknowledgement | S; same request fields/types/sources as C13; N producer/catalog adapter | None proposed | Original request tenant; consent; persisted request; acknowledge reference independently of quick progression | Request + received + creation identity + resident | Central acknowledgement reference; latest status via secured API |

**Idempotency implementation:** current `enqueue()` hashes `[organization_id, collection, source_id, event, stage, version, role, recipient_id]` into a 64-character key and outbox `_id`. The table's identities describe how to choose `stage/version`; keep the current deterministic hashing rather than using visible personal data in a header. Persist UUID versions on the business intent before fan-out. Do not create a new UUID on each retry. C17–C20 should follow the same scheme and require updates to the event catalog, resolver and schema verification where applicable.

Same-key retries must preserve the exact canonical payload. Current code stores only `payload_hash` and suppresses a changed retry; it does not persist the original canonical envelope for safe replay. That reduces accidental duplicate content but leaves uncertain outcomes unresolved. Section 11 specifies the required improvement. Keys remain under the guide's 128-character limit.

### 5.3 Fictional example envelopes

The following JSON is design material, not executable configuration. `external_tenant_id` and recipient are explicitly unprovisioned placeholders, not approved sending targets. Business names/IDs are fictional. Use real authorized E.164 recipients only during a separately authorized central acceptance test. Each example is a complete POST `/events` body; an `Idempotency-Key` header is additionally required. Central names shown equal local proposals only for readability.

#### C01 — U03

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.upcoming",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

#### C02 — U04

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.due_today",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

#### C03 — U05

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.overdue",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

#### C04 — U06/U07

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.follow_up",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

#### C05 — U01, issued

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.invoice.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500,
    "change": "issued"
  }
}
```

#### C05 — U02, revised

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.invoice.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500,
    "change": "revised"
  }
}
```

#### C06 — U08 full

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.payment.confirmed",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "payment_id": "PAY-DEMO",
    "billing_month": "2026-12",
    "amount": 7500,
    "receipt_number": "REC-0001",
    "pending_amount": 0
  }
}
```

#### C06 — U09 partial

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.payment.confirmed",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "payment_id": "PAY-DEMO",
    "billing_month": "2026-12",
    "amount": 2500,
    "receipt_number": "REC-0001",
    "pending_amount": 5000
  }
}
```

#### C07 — U10, owner recipient

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.payment.review_required",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500,
    "resident_name": "Example Resident",
    "amount": 2500,
    "reported_at": "2026-12-16T04:00:00+00:00"
  }
}
```

#### C08 — U11

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.payment.not_verified",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "invoice_id": "INV-DEMO",
    "invoice_number": "INV-2026-001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500,
    "reason": "The reported reference could not be matched. Please contact administration.",
    "reported_at": "2026-12-16T04:00:00+00:00",
    "rejected_at": "2026-12-16T05:00:00+00:00"
  }
}
```

#### C09 — U12, owner recipient

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "booking.action_required",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "booking_id": "BOOK-DEMO",
    "move_in_date": "2026-12-21",
    "hold_until": "2026-12-21T18:29:59.999+00:00",
    "status": "pending",
    "applicant_name": "Example Applicant"
  }
}
```

#### C09 — U17, owner recipient

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "booking.action_required",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "booking_id": "BOOK-DEMO",
    "move_in_date": "2026-12-21",
    "hold_until": "2026-12-21T18:29:59.999+00:00",
    "status": "ready_to_assign",
    "applicant_name": "Example Applicant",
    "onboarded_tenant_id": "RES-DEMO"
  }
}
```

#### C10 — U14, applicant recipient

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "booking.status_changed",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "booking_id": "BOOK-DEMO",
    "move_in_date": "2026-12-21",
    "hold_until": "2026-12-21T18:29:59.999+00:00",
    "status": "confirmed"
  }
}
```

#### C10 — U15, applicant recipient

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "booking.status_changed",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "booking_id": "BOOK-DEMO",
    "move_in_date": "2026-12-21",
    "hold_until": "2026-12-21T18:29:59.999+00:00",
    "status": "released"
  }
}
```

#### C10 — U16, applicant recipient

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "booking.status_changed",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "booking_id": "BOOK-DEMO",
    "move_in_date": "2026-12-21",
    "hold_until": "2026-12-21T18:29:59.999+00:00",
    "status": "expired"
  }
}
```

#### C11 — U20

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-DEMO",
    "change": "assigned",
    "joining_date": "2026-12-21"
  }
}
```

#### C11 — U21

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-ORIGIN",
    "change": "transfer_scheduled",
    "transfer_id": "TRANSFER-DEMO",
    "effective_date": "2026-12-28",
    "source_property_id": "PROP-ORIGIN",
    "source_unit_id": "UNIT-ORIGIN"
  }
}
```

#### C11 — U22

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-ORIGIN",
    "change": "transfer_completed",
    "transfer_id": "TRANSFER-DEMO",
    "effective_date": "2026-12-28",
    "source_property_id": "PROP-ORIGIN",
    "source_unit_id": "UNIT-ORIGIN"
  }
}
```

#### C11 — U23

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-ORIGIN",
    "change": "transfer_cancelled",
    "transfer_id": "TRANSFER-DEMO",
    "effective_date": "2026-12-28",
    "source_property_id": "PROP-ORIGIN",
    "source_unit_id": "UNIT-ORIGIN"
  }
}
```

#### C11 — U24, move_out_planned

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-DEMO",
    "change": "move_out_planned",
    "planned_vacate_date": "2026-12-31"
  }
}
```

#### C11 — U24, move_out_plan_cleared

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-DEMO",
    "change": "move_out_plan_cleared",
    "planned_vacate_date": null
  }
}
```

#### C11 — U26

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-DEMO",
    "change": "vacated",
    "vacated_date": "2026-12-31"
  }
}
```

#### C12 — U19 combined portal/allocation

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "portal.access_ready",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "tenant_id": "RES-DEMO",
    "login_id": "resident-demo@example.invalid",
    "assignment_id": "ASSIGN-DEMO",
    "joining_date": "2026-12-21"
  }
}
```

#### C12 — U19 unassigned portal, proposed omission of absent scope

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "portal.access_ready",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "tenant_id": "RES-DEMO",
    "login_id": "resident-demo@example.invalid"
  }
}
```

#### C13 — U27, owner recipient

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "maintenance.review_required",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "request_id": "MR-DEMO",
    "request_number": "MR-0001",
    "priority": "high",
    "category": "plumbing",
    "status": "open"
  }
}
```

#### C14 — U29

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "maintenance.status_changed",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "request_id": "MR-DEMO",
    "request_number": "MR-0001",
    "priority": "high",
    "category": "plumbing",
    "status": "in_progress"
  }
}
```

#### C14 — U30

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "maintenance.status_changed",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "request_id": "MR-DEMO",
    "request_number": "MR-0001",
    "priority": "high",
    "category": "plumbing",
    "status": "resolved"
  }
}
```

#### C15 — U31

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "agreement.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "agreement_id": "AGR-DEMO",
    "agreement_number": "AGR-0001",
    "start_date": "2026-01-15",
    "end_date": "2027-01-14",
    "status": "active",
    "change": "issued"
  }
}
```

#### C15 — U32 separate resident/owner envelopes

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "agreement.updated",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "agreement_id": "AGR-DEMO",
    "agreement_number": "AGR-0001",
    "start_date": "2026-01-15",
    "end_date": "2027-01-14",
    "status": "active",
    "change": "ending_soon"
  }
}
```

#### C16 — U33 building notice

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "announcement.published",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "announcement_id": "ANN-DEMO",
    "title": "Water maintenance notice",
    "message": "Water supply maintenance is planned for 18 December, 10:00–12:00. Contact administration for assistance.",
    "target": "building"
  }
}
```

#### C17 — U13, new local implementation

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "booking.request_received",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "booking_id": "BOOK-DEMO",
    "move_in_date": "2026-12-21",
    "hold_until": "2026-12-21T18:29:59.999+00:00",
    "status": "pending"
  }
}
```

#### C18 — U18, new local implementation

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "resident.registered",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "tenant_id": "RES-DEMO",
    "resident_name": "Example Resident"
  }
}
```

#### C19 — U25, new local implementation

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "occupancy.vacate_reminder",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "assignment_id": "ASSIGN-DEMO",
    "planned_vacate_date": "2026-12-31"
  }
}
```

#### C20 — U28, new local implementation

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "maintenance.request_received",
  "recipient": "<AUTHORIZED_E164_RECIPIENT>",
  "data": {
    "organization_id": "ORG-DEMO",
    "organization_name": "Example Residences",
    "property_id": "PROP-DEMO",
    "property_name": "Example Hostel",
    "unit_id": "UNIT-DEMO",
    "unit_label": "201 / 2",
    "request_id": "MR-DEMO",
    "request_number": "MR-0001",
    "priority": "high",
    "category": "plumbing",
    "status": "open"
  }
}
```

The cleared move-out example intentionally contains a conditional null because that is the local producer’s current behavior. It requires an explicitly nullable approved schema, or adapter changes to omit the field; do not submit it against a string-only schema. U34/U35 are button lookups within an existing execution and do not require new POST `/events` envelopes. Changing a due date or retrying a request does not justify changing its logical idempotency key arbitrarily.

## 6. Available, derived and missing information

| Information | Availability | Existing source | Integration consequence |
|---|---|---|---|
| Organization identity/name | A/D | `organizations._id`, `name`; source `organization_id` | Already mapped; external central identity is a separate namespace |
| Hostel/building and room/bed display | A/D | `properties.name`, `units.unit_number`, `room_number`, `bed_number` | Already mapped for scoped events; no invented branch entity |
| Resident/applicant/owner phones | A | `tenants.phone`, `room_bookings.phone`, `users.phone` | Normalize and require role-specific opt-in; arbitrary contact fields are not recipients |
| Resident name | A, partly mapped | `tenants.full_name`; booking `full_name` | Resident name currently exported for claim review, applicant name for owner booking alerts; add deliberate mapping for other templates that need it |
| Parent relationship and consent | N | Emergency contact fields alone are insufficient | New relationship model and consent role required |
| Invoice balances and due dates | A | `rent_invoices` amount/date fields | Use event snapshot for historical display; query current data for live balances |
| Overall resident outstanding balance | D | Sum appropriate `rent_invoices.pending_amount` for organization + tenant | Define treatment of under_review/waived/legacy inconsistencies; return under-review amount separately rather than presenting it as verified paid |
| Currency | N as explicit event metadata | No currency field in current WhatsApp payload/schema | Agree single-currency policy or add validated organization currency |
| Receipt number and payment detail | A | `payments.receipt_number`, `amount`, date/method/reference | Receipt number already exported; date/method/reference need contract changes if desired |
| Downloadable server receipt URL | N | jsPDF generates receipts in browser; authenticated document download is separate | New server receipt resource or authenticated portal route; no static invented receipt URL |
| Tenant payment proof | A, restricted | `claimed_payment.proof_url` and protected uploaded documents | Keep out of basic events; expose only authorized owner views if specifically required |
| Verified payment options/link | N for authoritative central response | Frontend QR/payment instructions and organization feature flags are insufficient | Replace placeholder instructions with verified per-organization configuration before any actual payment URL is sent |
| Administrator/booking contact | A, unmapped | `properties.booking_contact_phone`, `organizations.contact_details.phone` | Explicitly approve which contact is public and the fallback order; add field or protected lookup |
| Occupancy plan/history | A/D | `tenant_assignments` dates, transfer object and activity flags | Differentiate planned transfer, completed transfer, planned move-out and actual recorded vacancy |
| Actual arrival/check-in | N | `joining_date` is a plan/allocation date | Separate check-in action before claiming arrival |
| Deposit financial state | N | Contractual `security_deposit` amount exists | Cannot infer collected/refunded/deducted amount |
| Agreement document access | A/N | `document_path` and document records may exist | Existence/path is not a public signed URL; authorize access and confirm record linkage |
| Rules/checklist/document deadlines | N | Generic description/announcements/uploads exist | Add authoritative policy/checklist model; no fabricated due dates |
| Customer-safe resolution detail | A/N mapping | Request `notes`, `resolved_at` | Decide public versus internal note fields and map only public content |
| Consent evidence | Partial | `whatsapp_recipients.enabled`, `phone`, `updated_at`, `updated_by` | Add capture source, wording/version, granted/revoked times, proof reference and opt-out synchronization |
| Delivery/execution/correlation metadata | Partial | Outbox stores request ID/status, message ID/status and tracked time | Persist correlation, execution, callback, errors and uncertainty using confirmed response schema |

### 6.1 Concrete data-quality checks before a pilot

Run a separately authorized, aggregate-only data audit during implementation: count missing scope IDs and dangling references; invalid dates/month formats; unnormalizable phones; owners without an active matching organization link; resident/payment/invoice tenant mismatches; missing invoice/receipt/request/agreement numbers; contradictory payment flags/status; and announcements with unsupported targets. Do not copy raw customer records into a report. Validate agreement unit/property/tenant consistency: current creation verifies tenant/property but does not fully establish all unit/assignment relationships. Maintenance requests accept a property ID separately from the verified unit; dispatcher derives the actual property from the unit, but business APIs should enforce consistent records.

## 7. Templates and workflows to configure centrally

No template, workflow, provider or button object should be created in HousingApp. The following are central configuration requirements, pending approved event schemas and deployed UI verification.

| Central pack | Contracts | Template purpose and field discipline | Workflow requirements |
|---|---|---|---|
| Rent reminders | C01–C04 | Upcoming/due/overdue/follow-up wording using S + I only; distinct notification colors within Modern Branded style | Receive external event, bind discovered data, send approved template, retain original execution context, route actual configured reply IDs centrally; no duplicate central reminder timer |
| Invoice updates | C05 | New invoice and corrected due/balance; bind `change` | Branch only on approved `change`; do not mislabel revision as a fresh invoice |
| Payment/receipt | C06 | Amount received, receipt number, balance immediately after payment | Full/partial branch; Get Receipt/Check Balance fetch current scoped data when configured; never infer bank verification from a claim |
| Payment review | C07–C08 | Owner claim review alert and customer-safe rejection outcome | Separate audience treatment; review occurs in authorized business portal; no automatic payment approval button |
| Booking | C09/C10/C17 | Owner action, applicant received/confirmed/released/expired | Branch on actual stage/status; keep hold version/time context; do not extend/release a hold from a quick reply without a separately designed write API |
| Welcome/occupancy | C11/C12/C18/C19 | Portal ready, allocated room, transfer lifecycle, move-out plan/vacated, proposed reminder/registration | Branch on change/context presence; portal/login only when present; no credentials; do not promise deposit refund or actual arrival |
| Maintenance | C13/C14/C20 | Owner review, resident acknowledgement, progress/resolution | Bind actual request reference/status; optional HTTP lookup for latest status; public notes require approved field |
| Agreements | C15 | Issued agreement or ending term | Branch on `change`; preserve term context; protect document access; differentiate owner/resident using approved contract/mapping if different content is required |
| Notices | C16 | Approved title/message within centrally controlled branded design | Validate length, permitted content/category and recipient policy; no emergency delivery guarantee |

Follow the central guide's order: application → existing application/tenant association → sender/branding → approved event schemas → templates saved/reopened/published → workflows simulated/published/active → explicit event mapping → authorized discovery → separately authorized test. Do not create a duplicate tenant association because an intended UI control is unavailable.

Central templates must use existing Modern Branded design, authorized branding and real variables. Local publication is separate from Meta approval. The supplied guides require eligible approved templates for proactive messages outside the customer service window and appropriate sender/test-recipient authorization. These are acceptance dependencies from the guides, not evidence that any current template is approved. Verify current provider requirements with the platform owner at implementation time.

A quick reply resumes its original execution; central routing owns matching button IDs, wait states, branches and timeouts. New incoming “Hi” uses the centrally designated incoming workflow, not an arbitrary active external-event workflow. The intended single default incoming workflow per tenant/sender must be verified centrally. Native/session button constraints depend on provider mode; validate the guide's suggested three buttons and short labels rather than enforcing guessed universal limits in HousingApp.

No local runtime dependency on template ID, workflow ID/version or button ID is required. Central returned workflow/version metadata can be recorded for troubleshooting once its response contract is confirmed, but must not drive local business routing.

## 8. Interactive buttons and real-time business APIs

### 8.1 Button capability matrix

All buttons below are configured centrally. Existing browser JWT endpoints are useful business logic references, **not** pre-authorized central integration APIs. Quick-reply buttons do not inherently open a URL; choose a central quick-reply branch or a supported URL button deliberately. No payment/contact/document URL should be fabricated.

| Proposed button | Response | Present in original payload? | Latest data required? | Existing business API / implementation | Required secured integration work |
|---|---|---|---|---|---|
| View Fee Details | Invoice number/month, property/unit, due date, pending amount; label snapshot if historical | Yes for C01–C05/C07/C08; C06 lacks invoice number/due date | Not for clearly labeled original snapshot; yes for “current” details | `GET /api/v1/rent/invoices/{invoice_id}` (`get_invoice`) | Read adapter with scoped service authentication and recipient/invoice ownership checks; minimal response |
| Check Balance | Current invoice balance and/or resident aggregate; show payment under review separately | C06 includes post-payment snapshot, reminders include invoice snapshot; no resident-wide sum | Yes | Invoice list/get and `tenant_dashboard()` provide components; no approved service balance endpoint | New bounded organization + recipient balance resource; do not trust a customer-entered tenant ID |
| Payment Options | Current authorized collection instructions and, only if configured, real payment link | No verified link or payee instructions in current event data | Yes for actual payee/link; generic guidance can use payload and approved text | Payment recording/reporting APIs exist, not authoritative payment-link generation | New verified per-org payment settings/provider service and read API; phase 1 branch can give generic guidance without invented payee details |
| Get Receipt | Recorded amount, receipt number/date/method; protected receipt download if supported | Number/amount/month in C06; no document URL/date/method in payload | Verify current payment and resource access | `GET /api/v1/rent/payments`; `GET /api/v1/rent/invoices/{id}`; `generateRentReceiptPDF()` in frontend | New payment-specific read/receipt endpoint or authenticated portal handoff; return expiring scoped access, not filesystem path |
| Contact Admin | Approved hostel/organization phone or contact guidance | No actual admin phone in current payloads | Fetch if actual contact is promised; generic guidance needs none | Property and organization reads; contact fields in section 6 | Curated public-contact adapter; define fallback, consent to publish and active property/organization checks |
| Check Issue Status | Current request status, reference, category and approved public resolution detail | Reference/status/category/priority snapshot in C13/C14/C20 | Yes for current status | `GET /api/v1/maintenance/{request_id}` | New service adapter; verify request tenant or authorized owner; omit internal notes/photos unless approved |
| View Booking Details | Current status, requested date, hold end and assigned/onboarding context | Core snapshot in C09/C10/C17 | Yes for current status/expiry; derive hold expiry | Owner `GET /api/v1/room-bookings/requests`; public GET rooms is availability only | New minimal booking lookup bound to original booking applicant or owner; no existing public applicant status API |
| View Room Details | Current property/unit, assignment, move-in/transfer/move-out details | Relevant stage snapshot in C11; combined C12 subset | Yes if current allocation is requested | Owner `GET /api/v1/tenants/{tenant_id}`; tenant `GET /api/v1/tenant-dashboard`; units reads | New role-aware scoped allocation view; transfer event `assignment_id` refers to original assignment, not necessarily current one |
| View Agreement | Term/reference/status and authorized document access if present | C15 includes reference/date/status; no safe URL | Yes for current agreement/document | `GET /api/v1/agreements` with filters; protected document preview/download | New agreement lookup/authorization and document linkage validation; no automatic signature/renewal action |

U34/U35 are interactions, not additional pushes. Generic “contact administration” and “check available payment options in your portal” responses can be configured from the central guide without adding URLs or phone numbers. If the branch claims to return current information, implement the lookup first.

### 8.2 Proposed business lookup interface (not implemented)

Proposed paths are examples for contract review only; they do not exist today:

| Proposed read resource | Minimum input/context | Minimal returned business fields |
|---|---|---|
| `GET /api/v1/integrations/whatsapp/invoices/{invoice_id}` | Bound organization, external tenant, recipient identity, execution context | Invoice number/month/due/status/total/paid/pending and approved property/unit display |
| `GET /api/v1/integrations/whatsapp/residents/{resident_id}/balance` | Bound recipient resident and organization | Outstanding amount, under-review amount, currency if implemented, `as_of` time; bounded detail |
| `GET /api/v1/integrations/whatsapp/payments/{payment_id}/receipt` | Payment, invoice and resident binding | Receipt number/date/amount/method; optional separately authorized download grant |
| `GET /api/v1/integrations/whatsapp/bookings/{booking_id}` | Bound booking applicant or authorized owner | Current/derived status, move-in, hold end, permitted allocation details |
| `GET /api/v1/integrations/whatsapp/maintenance/{request_id}` | Bound request tenant or organization owner | Reference, current status/category/priority and public resolution |
| `GET /api/v1/integrations/whatsapp/agreements/{agreement_id}` | Bound agreement tenant/owner | Current term/reference/status and optional protected document access |
| `GET /api/v1/integrations/whatsapp/residents/{resident_id}/occupancy` | Bound resident/organization | Current assignment/display and approved dates/transfer plan |
| `GET /api/v1/integrations/whatsapp/properties/{property_id}/contact` | Bound organization/property/execution | Approved public administrator contact only |
| `GET /api/v1/integrations/whatsapp/properties/{property_id}/payment-options` | Same plus invoice/recipient context if needed | Verified payee/options and actual link only after payment capability is implemented |

Implement a dedicated least-privilege machine authentication mechanism agreed with the central team (for example short-lived scoped tokens with validated audience, or signed requests with timestamp/nonce). Do not give the platform an owner's browser password/JWT, accept the outbound integration API key as an inbound business credential, or trust the phone/entity IDs alone. Bind authenticated central application + external tenant to the local organization server-side. Bind original execution recipient to permitted business entities, including applicant versus tenant identity. Reject arbitrary ID substitution even for same-organization records owned by a different resident.

Return business JSON only. The central platform renders replies and manages button/conversation state. Use explicit `as_of`, safe error responses, limits, rate limiting, timeouts and audit correlation. Omit internal notes, KYC, password material, raw payment proofs and unrelated personal data. Honor current authorization and revocation when a button is clicked long after the original message. Do not require physical active occupancy to retrieve a former resident's own receipt if the agreed access policy permits it.

## 9. Recommended integration architecture and reusable components

```mermaid
flowchart LR
    A[Authorized business action or local schedule] --> B[Business record plus durable event intent]
    B --> C[Local intent drain and unique outbox]
    C --> D[Local eligibility, consent and scope checks]
    D --> E[Local-to-central event mapping and frozen envelope]
    E --> F[POST central events with stable idempotency key]
    F --> G[Central template, workflow, buttons and WhatsApp delivery]
    G --> H[Central request and message status]
    H --> I[Local reconciliation and owner delivery history]
    G --> J[Authorized HTTP business lookup on button response]
    J --> K[Proposed scoped business read APIs]
    K --> G
```

The diagram's frozen envelope and business read APIs are proposed improvements. Current code has a payload hash, not a fully persisted replay envelope, and has no dedicated central-to-hostel lookup API.

### 9.1 Integration-point assessment

| Integration point | Existing component to reuse | Necessary enhancement / boundary |
|---|---|---|
| Immediate business transitions | E11–E17 use inserted intent arrays or `append_intents()` on the same document update | Add only approved missing events C17/C18/C20; preserve transaction/recovery semantics; no provider call in request business transaction |
| Payment completion | E13 commits invoice arithmetic + pending payment operation, then idempotently creates receipt and confirmation intent; worker recovers interruptions | Reuse this pipeline; require a stable key from all payment callers; test concurrent and interrupted paths in isolated DB later |
| Claim reporting/rejection | E12 stores claimed state with intent; approval calls shared payment service | Keep reported/under-review distinct from paid; sanitize rejection reasons for public display |
| Booking holds | E14 validates quote, reserves unit, persists booking intents; E08 validates hold version/stage | Add applicant acknowledgement/consent capture if approved; validate failure recovery across unit/booking writes |
| Allocation/transfers/vacating | E11/E15 state transitions and recovery worker | Reuse terminal state hooks; expose correct source/destination/current assignment semantics |
| Maintenance | E16 owner alert and resident status intents | Add resident acknowledgement; enforce coherent unit/property scope and public versus internal text |
| Agreements | E17 create intent; E07 daily ending-soon scheduling and successor check | Make expiry schedule configurable, validate relationships/date formats and consider missed-run recovery |
| Announcements | E17 owner opt-in + E07 per-recipient fan-out | Validate target; cap and batch recipient expansion; distinguish historical publication audience from changing occupancy |
| Scheduled reminders | E04 policy + E07 scheduler + E09 revalidation | Reuse configurable rent stage times/days; extend generalized policy for agreements/vacating and quiet hours; no hardcoded new offsets |
| Organization credentials | E05 encrypted key/reference resolution; E04 admin key UI | Confirm externally assigned ID independent of Client Code; secret rotation/versioning/audit and recoverability |
| Event discovery/mapping | E06 health/catalog verification; E10 GET events | Obtain approved JSON/response schema, validate full shape/version and refresh with drift handling |
| Hostel enablement | `properties.whatsapp_enabled`; dispatcher property joins | Reuse property boundary; approve org-only events and cross-property transfer policy; optional per-property event overrides |
| Consent | E06 recipient API + E09 current phone matching | Add evidence and self-service opt-in/out, applicant capture, parent relationship only if separately approved |
| Persistent outbox/duplicates | E07 unique `_id`, append/drain semantics; E09 worker lease | Persist exact first-submit envelope, safe recovery/uncertain state, backpressure/retention and operator actions |
| Retry/failure handling | E09 backoff and stable key; E10 HTTP classification | Preserve sanitized reason code/status; differentiate config failure, dead letter and uncertain outcome; retain same envelope on retry |
| Delivery reconciliation | E09 polling and owner history endpoint | Add full lifecycle/correlation metadata, message-ID discovery if supported, bounded polling and timeout visibility |
| Optional callbacks/cancellation | None implemented | Only add after approved callback/cancel contract; polling can remain primary; cancellation is not recall |
| Settings UI | E21 org timing/key and property controls; announcement checkbox | Add mapping/verify, consent audit and delivery history UI; shared account alert toggles are local React state, not dispatcher policy |
| Other communication | E19 notifications/SMTP; manual `wa.me` links | Retain as separate channels; clearly describe queued versus delivered; no local message design engine |

### 9.2 Existing local administration APIs

All paths below are under `/api/v1`.

| Method/path | Access and current capability |
|---|---|
| `POST /super-admin/organizations`, `PUT /super-admin/organizations/{org_id}` | Super admin; organization entitlement/key, schedule settings; new key status validation |
| `GET/PUT /super-admin/organizations/{org_id}/whatsapp` | Super admin; inspect/save central tenant and event mapping; encrypted credentials managed in org editor |
| `POST /super-admin/organizations/{org_id}/whatsapp/verify` | Super admin; health/catalog checks and verification reset protection |
| `GET /super-admin/organizations/{org_id}/whatsapp/platform/{operation}` | Super admin; operation is templates/events/usage/health; read proxy using server-held secret |
| `PUT /super-admin/organizations/{org_id}/whatsapp/recipients/{role}/{recipient_id}` | Super admin; tenant/owner/applicant enable/revoke, normalized current phone assertion |
| `POST /properties`, `PUT /properties/{property_id}` | Organization owner; persist property `whatsapp_enabled` |
| `POST /rent/remind` | Owner; in-app notifications and WhatsApp intents, not delivered-message count |
| `POST /announcements` | Owner; optional `send_whatsapp` plus in-app publication |
| `GET /whatsapp/deliveries?property_id=...&page=...&limit=...` | Owner; sanitized organization-scoped queue/request/delivery history, optional origin/destination property filter |

The frontend API client has no dedicated WhatsApp mapping, verification, recipient or delivery-history API module wired to pages in the inspected tree. Organization and property settings are implemented; end-to-end operational management remains API-driven. Usage proxy is not central cost monitoring reimplemented locally.

### 9.3 Central API contract verification table

Base URL from the supplied guide and local default: `https://bot.skillscanjobs.site/api/v1/integrations`. HousingApp must remain an external consumer. No calls were made during this assessment.

| Central endpoint | Scope in guide | Existing local use | Required contract confirmation |
|---|---|---|---|
| `POST /events` | `events:write` | Primary outbound event API, bearer key and Idempotency-Key | Required envelope/schema/version, acceptance/replay shape, request/correlation fields and error codes |
| `POST /messages` | `messages:write` | Not implemented/needed for main path | Optional direct-send modes and bodies require OpenAPI; do not introduce as fallback to missing workflows |
| `GET /events` | `events:read` | Discovery/verification | Code assumes `success`, `events[]`, `event_name`, `pinned_version`, `input_schema`; guide does not guarantee exact response shape |
| `GET /templates` | `templates:read` | Admin read proxy | Catalog shape and approval metadata; listing is not approval |
| `GET /requests/{request_id}` | `requests:read` | Request-level tracking | Code assumes nested `request.request_id`, `api_status`, `delivery_status`; obtain execution/callback/error/correlation and message-list schema |
| `GET /messages/{message_id}` | `messages:read` | Implemented when a message ID is available | Code assumes nested `message.message_id`, `status`, optional request ID; current normal submission/request parser does not populate message IDs |
| `GET /usage` | `usage:read` | Admin proxy | Units, tenant attribution and estimate versus confirmed billing labels |
| `GET /status` | `status:read` | Credential validation/verification | Code assumes `available`, `whatsapp_enabled`, `whatsapp_configured`, `external_tenant_id`; explicitly verify |
| `POST /requests/{request_id}/cancel` | `requests:cancel` | Not implemented | Eligibility, body/response schema and race semantics; no promise of provider recall |

All documented GETs should carry the assigned `external_tenant_id` query. Current client does this and sends an organization-resolved bearer key, never a Meta token. Its HTTPS-only URL validator and disabled redirects are useful protections. Minimum operational scopes depend on enabled operations: events write/read, status read and request read for base automation; message read for message tracking; template/usage reads only for their admin functions. Do not request direct-message/cancel scopes until needed.

The guide's 202 response is queued acceptance, not delivery. Current code labels a submission `accepted`, but accepts any HTTP success with `success=true` and a request ID. Confirm which successful status codes represent original/replayed submissions and validate each against approved semantics.

## 10. Organization and hostel configuration requirements

| Level | Already implemented | Required decisions / extensions |
|---|---|---|
| Deployment | `WHATSAPP_DELIVERY_ENABLED` default false; HTTPS API base; master key; `WHATSAPP_SEND_HOUR` | Pilot kill switch, production secret provisioning/rotation, dedicated worker supervision/health |
| Organization | `settings.feature_whatsapp`; `whatsapp_integrations` per organization; key validation; central external ID/events/verified timestamp | Confirm central application/tenant association and external ID; contract schema/version snapshots; last discovery/verification and environment; no local sender/Meta credentials |
| Rent schedule | `settings.whatsapp_rent_notifications`: default time, per-stage enable/time and days, payment_confirmation | Existing defaults are upcoming 3 days before, due today, overdue 2 days after, follow-up 5 days after, 09:00 IST; they are configurable, not mandatory business rules |
| Other schedules | Agreement 30 days before expiry and deployment send hour are currently fixed | Configurable agreement/vacate offsets/times, frequency, quiet hours, catch-up windows and timezone; store policies, not code constants |
| Property/hostel | `properties.whatsapp_enabled` default false | Inherit org integration; decide optional event/schedule overrides without creating another central identity; apply org kill switch first |
| Recipient | `whatsapp_recipients` role/id/org/phone/enabled/update actor/time | Evidence, consent purpose/version/source, revocation timestamps, phone confirmation, applicant-to-resident consent handling and self-service preferences |
| Notification type | Rent switches/payment confirmation; announcements opt in per publication | Operational type-level enablement and volume budgets; no unsupported local template editor |
| Mapping | Dict of local name → central name; verification reset on edits/credential replacement | Approved contract versions/hashes, periodic refresh and operator drift handling; never store fixed workflow/template/button IDs as business routing |
| UI | Super-admin org key/timing editor, property switch, announcement checkbox | Mapping/discovery/verify screen, consent capture/audit, delivery history/failure states and explicit queue semantics |

The fixed `INDIA_TIME` offset is UTC+05:30, not a configurable timezone. For a single-country rollout, explicitly approve IST. For broader use, add an organization IANA timezone and consistent date calculations, with an inherited property override only if needed. Avoid mixing UTC vacancy dates (`vacate_tenant`) with IST schedule dates without agreeing business-day semantics.

Rent policies already allow stage switches, offsets of 1–365 days where applicable, a default time and per-stage overrides. Extend this mechanism instead of hardcoding new reminder timings. Define whether schedule changes affect unsent rows, already attempted rows or future billing cycles. Keep HousingApp responsible for timing; central workflows should not run an overlapping independent reminder cadence.

## 11. Security, reliability, duplicates and material findings

### 11.1 Existing protections worth retaining

- Organization-scoped integration storage, unique external tenant ID and recipient indexes; mapping `_id` is one organization. Outbox `_id` is a unique logical event hash.
- AES-256-GCM encrypted organization API keys with fresh nonce and organization/external-tenant associated data; master key is server configuration. Legacy environment references use a restricted variable-name pattern. GETs expose key-configured state rather than decrypted keys.
- Pydantic secret fields and a redacted organization validation error handler; sanitized platform exceptions and worker logs; HTTPS-only API base and no automatic redirects.
- Durable source intents written alongside transitions, idempotent `$setOnInsert` fan-out, conditional lease ownership, bounded send retries and current-state/consent/property checks before each send.
- Invoice reminders exclude paid/waived/under-review claims, coalesce overlapping notifications and use current pending balances. Claim approval calls the shared payment operation pipeline.
- Accepted request status is stored separately from provider delivery. Owner history omits payloads and recipient phone numbers.

These are code-level protections, not proof of production secret management, index health, policy compliance or end-to-end delivery.

### 11.2 Findings and required mitigations

| Finding | Evidence / practical consequence | Recommended resolution before relevant rollout |
|---|---|---|
| Approved API schema missing | E06/E10 parse specific response keys beyond the draft's guarantees; optional contracts explicitly unconfirmed | Obtain versioned OpenAPI; pin/test response and discovery adapters; record central schema versions and drift |
| New credential external ID tied to Client Code | E05 `prepare_credential()` sets `external_tenant_id=client_code`; encrypted mapping PUT rejects changing external ID | Central must provision matching ID or add an explicit validated assigned-ID field; never substitute internal/resident IDs |
| Schema verification incomplete | E07 `incompatible_mapping()` checks required names, simple top-level types and additionalProperties; no full nested/enum/format/bounds validation | Validate actual payloads against approved schemas before submission and detect breaking remote changes; schema absence must not imply readiness |
| Optional null mismatches | E09 org-only scope has null IDs; E08 cleared plan emits null; assigned occupancy can include `booking_id:null`; compatibility assumes strings | Agree nullable/omission semantics per event variant, normalize adapter and test each variant; do not fill placeholders |
| Partial context ambiguity | Same central event may serve owner/resident or manual/scheduled cases; role/stage not always sent in `data` | Use same content where appropriate or approve explicit audience/origin fields/new mapping variants; central cannot branch on unavailable fields |
| No exact replay envelope | E09 recomputes data and stores a hash, suppressing `retry_payload_changed` | Persist encrypted/minimized canonical first-submit envelope and exact logical key; recheck current eligibility, then replay unchanged or reconcile/cancel; never silently create new key after timeout |
| Lost acceptance / retry limit uncertainty | HTTP timeout could follow central acceptance; six attempts or payload/state change can end as local failed/suppressed while central is still executing | Add explicit uncertain/reconciliation_required status and operational lookup using documented IDs/key support; seek central key lookup capability if request ID was lost; never claim definitely unsent |
| Unhandled parser failures can bypass bounded retry accounting | E06/E10 assume list/dict/key shapes; unexpected shapes may throw outside `PlatformError`, leaving leased rows cycling before attempts increment | Validate response shape defensively; quarantine contract errors with sanitized reason; ensure leased-row recovery is bounded and observable |
| Tracking omits lifecycle dimensions | E09/E10 store `api_status` as request_status, omit execution/callback/errors/correlation, and ignore returned workflow metadata | Persist approved fields independently; request accepted/completed is not provider delivered/read; preserve request and correlation IDs |
| Message-level tracking not normally populated | E10 submit parser only returns request_id/status; request parser does not return message IDs | Use confirmed request message discovery if supported; otherwise clearly label aggregate request tracking; do not invent message IDs |
| Tracking expiration has no explicit terminal uncertainty | E09 stops polling after seven days; one accepted row per loop, repeated polls about five minutes apart | Configurable poll/backoff/budget and `tracking_expired/unknown` outcome; fair batching at volume; stop on approved request/execution terminal states |
| Configuration disabled after central acceptance | E09 pre-dispatch checks cannot stop an accepted workflow; tracking uses verified mapping, which rotation/edit may reset | Preserve read reconciliation capability for historical accepted requests and correct credential scope; implement supported cancellation/pre-delivery checks only after contract approval |
| Consent is an admin assertion | E06 compares current phone and writes enabled/update audit only; no capture evidence or central opt-out callback | Add traceable consent/revocation and opt-out synchronization. Do not infer consent from possessing a phone or making a booking |
| Applicant consent capture absent | E14 RoomRequest has no opt-in field; recipient enablement is admin-only and applicant record appears after submission | Add explicit capture with persisted evidence and role-bound consent; do not copy applicant consent to resident automatically without approved identity/purpose rules |
| Org-only property gate gap | E09 permits unassigned tenant/announcement context with no property | Decide whether org-only notifications are allowed and define the setting; never arbitrarily choose a hostel to satisfy a required field |
| Historical sends suppressed on verification changes | E09 requires intent/scheduled time at or after `verified_at`; editing/rotating maps can suppress old unsent work | Keep safe default; expose suppressed reason and define controlled reconciliation/replay policy. Approve backfill explicitly per business event |
| Missed scheduled days | E07 queries exact due/end date offsets for today; downtime past the day can miss reminders; scheduled rent stale checks suppress old days | Add configurable catch-up windows/watermarks with dedupe and latest-eligibility checks; do not replay all historical reminders blindly |
| Several timings hardcoded | Agreement lead 30 days, IST, 12-hour coalescing, one-day immediate-event max age, six attempts and seven-day tracking are constants | Expose business schedule policies; choose operational retry/TTL/coalescing values explicitly and centrally document responsibilities |
| Intent fan-out scale/recovery | E07 drains up to 100 sources/collection, can expand all tenants before pulling intent; repeated scans after crash are deduped | Add recipient pagination/cursor/checkpoints for large broadcasts, backpressure, queue health and retention; bound source intent growth |
| Per-web-process workers | E01 launches workers in every process; leases/deterministic keys reduce duplicates but scheduling scans still multiply | Supervise a dedicated worker or explicitly size web-worker topology; retain atomic leases, test stale-lease recovery and monitor heartbeats |
| Recovery runs even with delivery disabled | E09 worker still recovers pending business payments, drains intents and schedules; switch only prevents send/track | Do not describe global flag as freezing business writes/queueing; separate worker duties/health if operationally needed |
| Source deletion after intent drain | E09 suppresses missing sources; eventual consistency across related writes may fail scope/data lookup | Define retention of source history, business-write completion boundaries and recoverable versus permanent missing-source conditions |
| Announcement target/contact validation | E17 target is free string; audience expansion and property context can change before delivery | Validate audience IDs/target; snapshot publication intent and agree membership semantics; require current consent; dedupe by recipient |
| Business read routes are browser-oriented | E03/E12/E16/E17 use interactive JWT roles; some relationship joins rely on IDs without org in every filter | Build narrow machine-auth adapters with independent full scope checks; no general-purpose central owner session |
| Placeholder payment instructions | `frontend/src/pages/tenant/TenantDashboardPage.tsx` contains a hardcoded UPI/QR instruction; platform UI settings alone do not validate payee | Exclude it from event contracts; introduce authoritative verified org payee/provider integration before Payment Options returns actual payment destination |
| UI delivery claims | E12 `/rent/remind` counts in-app notifications/intents; `RentPage.tsx` and `InvoiceDetailModal.tsx` say reminders sent | Change wording to notification created/queued; show central acceptance and delivered/read only when reconciled |
| Master-key lifecycle absent from data model | E05 ciphertext has no persisted key identifier/version for multi-key decrypt; loss of master key loses decryptability | Secret-store backup, rotation procedure and key-version support; keep key out of logs/git; audit credential operations without secret values |
| Broad settings versus actual effects | Shared alert toggles are React state; super-admin generic cron settings are distinct from WhatsApp rent policy | Connect only actual persisted notification policy controls; label unsupported settings accurately |

### 11.3 Error handling requirements

| HTTP/outcome from supplied guide | Required local behavior | Current status |
|---|---|---|
| 202 / documented successful replay | Save request/correlation and queued acceptance; reconcile, never mark delivered | Request ID saved; correlation and full metadata missing |
| 400 / 422 | Permanent validation quarantine; correct mapping/data first | Nonretryable generic platform failure, insufficient diagnostic classification |
| 401 | Disable/flag invalid credential and notify authorized operator | Nonretryable generic failure; credential validation exists at setup |
| 402 | Flag billing/subscription eligibility for operator | Generic permanent failure today |
| 403 | Distinguish scope/tenant/consent issue without exposing secrets | Generic permanent failure today |
| 404 / WORKFLOW_NOT_FOUND | Recheck published active mapping; no arbitrary workflow/direct-send fallback | Generic permanent failure today |
| 409 | Reconcile same-key/different-body conflict; retain evidence | Generic permanent failure today; never change key automatically |
| 429 | Honor Retry-After with bounded backoff/jitter and retry budget | Parses numeric/date Retry-After and retries; no jitter; delay capped at one hour may be shorter than a larger provider Retry-After |
| 5xx / timeout | Same exact logical envelope/key, backoff, distinguish unknown acceptance | Retries same key with hash check; canonical envelope and uncertain lifecycle missing |
| Invalid/ambiguous 2xx body | Treat as contract error or uncertain acceptance, not delivered | Some invalid JSON/shape cases retry; validate all nested types explicitly |
| Callback replay / out of order | Verify agreed signature, persist first, dedupe stable callback event ID, avoid status regression | No callback receiver; approved contract needed first |

Use a configurable retry policy with jitter, maximum elapsed time and a `not_before` that respects server Retry-After even when it exceeds normal backoff caps. Keep sanitized HTTP status/error code, attempted contract version and request/correlation IDs. Exclude API key, authorization headers, full provider bodies, customer phone and raw payload from logs. Operators need useful failure categories without sensitive data.

### 11.4 Required security and reliability acceptance tests (future isolated environment)

The existing tests cover partial payment publishing/idempotency/retry/tracking, dispatch revalidation, organization isolation, announcement property gates, claim review/rejection/approval, schedule inheritance/toggles and worker recovery. Credential tests cover encryption, invalid key/tenant mismatch, rotation/preservation, legacy references and gates. Those are useful to retain; they are not a substitute for real central API conformance.

Before the pilot, verify at least:

1. Approved event discovery/schema, each required/optional/null variant, wrong type/missing field, inactive/missing mapping and stale schema version.
2. Authorized tenant and recipient only; cross-organization and cross-resident ID substitution; suspended organization and disabled property; transfer origin/destination gates; no phone/secret leak in errors.
3. Consent capture/revoke, central opt-out synchronization, phone changes, applicant onboarding and clicks from an old execution after revocation.
4. Full/partial/manual/approved-claim payment once, duplicate/reordered client requests, concurrent partial payments and interrupted pending-payment recovery. Claim report alone must never emit confirmed payment.
5. Same key/same envelope replay returns same logical request; same key/different envelope conflict; worker crash before/after POST; lost 202 response; lease expiry and recovery with uncertain outcomes.
6. Configurable schedule time/offset/disable, date change, missed-run catch-up, current balance changes, paid/waived/under-review suppression, coalescing and key stability across restarts.
7. Provider failure and delayed delivery, request versus execution versus delivery status, missing message IDs, seven-day/approved timeout handling, callback replay/out-of-order if enabled.
8. Every central button branch, authenticated live lookups, historical snapshot wording, no invented contact/payee/receipt URLs, provider-approved send mode and authorized test recipient.
9. Dedicated worker scaling/heartbeat, bounded broadcast fan-out, tracking backlog, retention, dead-letter/uncertainty operation and rollback including already accepted requests.

No such tests were executed in this analysis because existing suites modify a database. Implementation validation must use a separately provisioned isolated test database and authorized central sandbox.

## 12. Required frontend, backend and database changes

These are planned changes only; none were implemented.

### 12.1 Frontend

Reuse the organization key/schedule editor, property switches and announcement checkbox. Add an operational integration screen for authorized discovery, local-to-central event mapping and verification, with no template/workflow editor. Add role-specific recipient consent capture/revocation and auditable status; make applicant consent part of public booking only after wording/purpose approval. Add owner delivery history with queued/accepted/delivered/read/failed/suppressed/uncertain labels, request/correlation links where permitted, retry/reconciliation guidance and property filters.

Correct reminder success wording to reflect local notification/queue creation. Distinguish manual `wa.me` sharing from tracked central automation. Connect approved recipient preferences to persisted backend policy; existing account toggle state is not effective policy. Extend configurable agreement/vacate schedules and optional property overrides only after priority approval.

### 12.2 Backend

Strengthen existing WhatsApp services and adapters rather than adding a second client/engine. Validate the approved API shapes and full event schemas; refresh discovery and detect drift. Add exact-envelope persistence and uncertainty-aware reconciliation, full lifecycle metadata, reason classification, rate-limit handling and operator controls. Preserve existing durable intent and payment recovery patterns.

Add only approved missing event producers C17–C20 and their local catalog/resolver entries, avoiding duplicate combined welcome/allocation notices. Generalize agreement/vacate scheduling, catch-up/timezone policies and event switches. Implement narrow secured read adapters for buttons before promising current responses. Optional cancellation/callback support waits for the approved specifications. Harden relationship validation in business writes and service lookups so WhatsApp does not amplify inconsistent source data.

### 12.3 Database/storage design proposals

| Existing collection / target | Reuse | Proposed additions / indexes |
|---|---|---|
| `organizations.settings` | Feature flag and rent notification policy | General event policies, agreement/vacate schedule config, approved timezone/currency only when modeled, budget/quiet hours |
| `properties` | Organization boundary and `whatsapp_enabled` | Optional inherited policy overrides, approved public support/payment configuration references; never central Meta credentials |
| `whatsapp_integrations` | Organization `_id`, unique external ID, encrypted credential or legacy reference, mapping and verification | Assigned ID independent of Client Code where needed, central environment/application reference, credential encryption key version, contract catalog snapshot/hash/version/refreshed time, sanitized configuration audit |
| `whatsapp_recipients` | Unique org + role + recipient ID, current phone, enabled/update actor/time | Consent grant/revoke history or separate append-only evidence collection; purpose/text version/source/proof/time; opt-out source; phone confirmation state |
| Source `whatsapp_pending` | Durable intent on business record | Approved event variants and persisted stable transition/version; bounded backlog visibility |
| `whatsapp_outbox` | Unique deterministic `_id`, availability/tracking/org/property indexes | Frozen canonical envelope protected at rest, payload/schema version/hash, correlation/execution/callback state, sanitized error classification, uncertainty/reconciliation fields, tracking deadline and historical credential scope reference |
| `rent_invoices.pending_rent_payments` | Recoverable payment operation state | Retain until durable completion; all callers should supply consistent operation keys |
| Optional callback ledger | Absent | Only if callbacks approved: unique central event ID per scoped source, signature verification result, received/applied times and bounded payload retention |
| Optional integration access/audit records | General audit collection exists | Least-privilege machine principal/scopes, external-to-local tenant binding and lookup audit without personal payloads |
| Existing `payments`, documents | Receipt fields and protected storage | Server receipt resource or safe document linkage only if approved; short-lived access grants, no static public file path |

Do not create a local templates collection, workflows graph table, button router, Meta credential store or sender-approval subsystem. Define migration/backfill/retention plans during implementation; a schema proposal does not authorize applying migrations now. Ensure index creation failures are visible: generic `_create_indexes()` currently catches/logs broadly, while WhatsApp indexes are created separately and can affect startup. Repeated startup index work, including legacy index changes, is another reason no application startup was used in this assessment.

## 13. Prioritized implementation roadmap

### Phase 1 — High-priority business notifications

**Scope:** U01–U11, U14 and U19/U20 where consent/onboarding is ready. This yields useful resident billing/payment communication and actionable owner verification alerts with existing source data. Start with a smaller subset—one reminder, one payment confirmation and one claim review outcome—then enable remaining phase 1 rows after evidence passes. Booking confirmation depends on applicant consent capture; do not enable it just because its event producer exists.

**Dependencies and work:** central owner provides approved OpenAPI, assigned external ID/scopes and event schemas; confirm Client Code behavior and consent policy; fix high-risk schema/null/replay/tracking gaps; provision secrets and operational UI; centrally configure approved Modern Branded templates and published active mappings; resolve source data quality. Reuse configurable rent settings and existing payment/outbox code.

**Exit criteria:** approved catalog/contracts discovered for pilot organization; authorized test recipient and sender/mode; one property enabled; actual business-trigger acceptance, delivery and dedupe evidence; negative tenant/consent/schema cases pass; current balance/claim suppression works; loss-of-acceptance recovery is observable. Keep global production delivery disabled until separately authorized implementation acceptance. This assessment does not enable it.

### Phase 2 — Operational notifications and interactive responses

**Scope:** U12/U13/U15–U18, U21–U33 and U34/U35; secured business lookups for fee/balance/receipt/booking/maintenance/occupancy/agreement/contact. C17–C20 require hooks/catalog work; generic registration and complaint acknowledgement should be enabled only where they add value beyond combined messages. Agreement/vacating reminders need configurable timing.

**Dependencies and work:** machine-auth lookup specification and execution-to-recipient binding; safe public contact/receipt access; improved consent experience and applicant-to-resident handling; central button integration configuration; worker batching/catch-up; operational type switches and broad audience validation. Payment Options may initially return only generic guidance; actual payment destination depends on verified collection configuration.

**Exit criteria:** each button resumes the correct central execution and cannot read another resident's records; snapshots versus current values are clear; changing booking/transfer/claim state suppresses stale notices; worker/broadcast scale is measured; agreement, closure/coalescing and opt-out cases pass.

### Phase 3 — Advanced automation and additional scenarios

**Scope:** only approved future capabilities: verified payment links/gateway reconciliation, parent/guardian communication, deposit ledger/refunds, formal admissions/physical check-in, required-document checklist/deadlines, staff assignment, visitor management, owner digests and emergency acknowledgement/escalation. Optional callbacks and cancellation may be introduced earlier if required to resolve phase 1 reliability gaps and an approved contract is available.

**Dependencies and work:** implement the missing business models first, then agree event names/fields and central workflows. Do not generate “ready” event contracts from absent data. Add per-property timezone/policy overrides only if business operations require them.

**Exit criteria:** business records are authoritative and auditable, contact/consent relationships are proven, integrations meet their own acceptance requirements, and central event schemas are approved and discoverable before live dispatch.

### Rollback and operational handover

Disable local global/org/property/type switches to stop new dispatch as appropriate; leave reconciliation available for already accepted requests. A central accepted message may still be sent after local disablement. Request cancellation only where the approved central endpoint supports it; never describe cancellation as guaranteed recall. Preserve outbox/request/correlation records and pending business-payment recovery, reconcile uncertain outcomes, and do not replay suppressed history automatically on re-enable.

Handover should record approved API/event schema versions, central application/tenant identity, actual mappings and central published version references, consent policy, safe test evidence, operator/support ownership, worker/reconciliation dashboards, key recovery procedure and rollout/rollback criteria. Store no secrets or customer payloads in the handover report.

## 14. Risks, blockers and cross-platform dependencies

| Dependency / blocker | Owner | Impact / required evidence |
|---|---|---|
| Versioned OpenAPI and optional callback/cancel specifications | Central platform owner | Blocks confident schema/reconciliation implementation; draft guide examples are insufficient guarantees |
| Final event names and schemas, including null/context variants and optional audience fields | Joint business/backend/central team | Blocks safe template binding/mapping; approve C01–C16 first, additions separately |
| Assigned external tenant versus local Client Code | Joint administrators | Encrypted onboarding fails or mis-scopes if assumption is wrong; require explicit provisioned identity evidence |
| Active published workflows, templates/approvals and correct sender/test recipients | Central admins | Health and 202 alone do not prove execution/delivery eligibility |
| Application–tenant UI/default incoming routing completion | Central platform owner | Guide explicitly marks completion unconfirmed; verify deployed controls and routing behavior |
| Consent evidence and opt-out propagation | Business + local backend + central team | Current enabled flag alone cannot establish consent provenance; both sides must stop future sends after withdrawal |
| Canonical replay and uncertain outcome handling | Local backend + central API owner | Timeout/state changes can leave accepted messages locally suppressed/failed; avoid duplicate new keys |
| Live lookup authentication and recipient binding | Joint integration/security owners | Blocks safe interactive current information; browser APIs are not sufficient integration endpoints |
| Real payee/contact/receipt/document sources | Business + local backend | Blocks actual payment/receipt/contact links; placeholder frontend content is not authoritative |
| Worker supervision, capacity, retention and monitoring | Local operations | In-process execution and bounded scans/polls require measured pilot capacity and backlog alerts |
| Production data/index quality and deployment parity | Local operations/backend | No live data or deployed revision was verified; current working tree tests include pre-existing edits |
| Notification volume, billing and message-category policy | Business + central admins | Approve cadence/budgets and cost labels; central usage estimate is not a confirmed invoice |

## 15. Business decisions requiring approval before implementation/configuration

These are review items, not requests to change anything during this analysis.

1. Approve the phase 1 use cases and distinguish resident, applicant and owner messages. Decide whether plain registration/complaint acknowledgements add value beyond combined notifications.
2. Finalize central event names, exact required/optional fields, enum/date/null rules, currency policy and schema versioning. Decide whether central workflows need explicit recipient_role/manual_origin fields that are not currently exported.
3. Confirm whether central `external_tenant_id` is guaranteed to equal the organization Client Code. If not, approve an explicit separately assigned ID in configuration.
4. Approve consent wording, capture evidence and retention; self-service revoke and central opt-out propagation; applicant-to-resident transition rules. Parent/emergency-contact messaging requires a separate business decision and model.
5. Approve property versus organization-only notification gates and cross-property transfer behavior. Decide whether unassigned residents may receive portal/organization notices when every property is disabled.
6. Approve configurable reminder stages/times, timezone, quiet hours, catch-up and coalescing. Current rent defaults are proposals already implemented, not mandatory cadence. Define agreement/vacate policies instead of accepting hardcoded 30-day logic.
7. Define payment confirmation wording: confirmed means recorded/owner-verified in this app; a reported claim remains unverified. Approve how post-payment snapshot balances and current balance responses are labeled.
8. Approve public administrator contact source/fallback, actual collection destinations and receipt/agreement access method. Exclude placeholder UPI/QR values and permanent invitation secrets.
9. Approve minimal live lookup scopes/data and machine authentication; decide which button branches can initially use historical event context versus require current data.
10. Approve announcement audiences, broadcast limits and content ownership. Define urgent communication expectations separately from WhatsApp delivery status; no implied emergency guarantee.
11. Approve replay/backfill/reconciliation and operator retry permissions, source/payload retention and master-key recovery. Define handling of pre-verification intents, edits/rotation and already accepted messages.
12. Name the central/local operational owners, authorize a test organization/property/recipient and acceptance evidence, and approve a staged rollout only after implementation validation. No such rollout or test send is authorized or performed by this document.

## 16. Assessment completion and review checklist

This report supplies an evidence-backed application/module inventory, 35 use cases with all requested matrix fields, 20 proposed event contracts (16 already named locally and four additions), 34 fictional payload examples, source/missing-field distinctions, central template/workflow requirements, live button API plans, local configuration/reuse/gap analysis, security/reliability requirements, phased roadmap and approval decisions.

Review priority is: agree scope/consent/external identity → obtain approved central schema → resolve replay/tracking/null-policy gaps → configure and test centrally in an authorized environment → implement approved local enhancements → pilot one property → expand with observed delivery evidence. Only the assessment artifact has been created; deployment, database, template/workflow configuration and message delivery remain outside this task.

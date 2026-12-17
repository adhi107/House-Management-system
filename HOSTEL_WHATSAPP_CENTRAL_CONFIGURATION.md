# Centralized WhatsApp Configuration Specification

16 December 2026 · Fee, invoice, payment confirmation and payment verification scope only.

## 1. Scope and configuration boundary

Use the existing HousingApp consumer, outbox, schedules, organization credentials and local-to-central mappings. Configure templates, variables, buttons, workflows and event contracts **centrally**. No duplicate integration, local designer, workflow engine or button router is required.

This specification describes the current working tree. The eight names below exist in `backend/app/services/whatsapp_events.py:EVENT_FIELDS`; their central provisioning is not verified. Discover authorized central events with `GET /events` and agree exact contracts before mapping them. The external guide is a draft: obtain the approved versioned OpenAPI to confirm discovery, acceptance and status response schemas. No central API calls, messages, configuration changes or database access were performed for this document.

Evidence shortcuts used throughout:

| Ref | Existing source |
|---|---|
| EV | `backend/app/services/whatsapp_events.py`: `EVENT_FIELDS`, `incompatible_mapping`, `enqueue`, `schedule_daily`, `reminder_eligible`, `payment_under_review` |
| PL | `backend/app/services/whatsapp_payloads.py`: `rent_data`, `fields`, `scoped` |
| DL | `backend/app/services/whatsapp_delivery.py`: `property_context`, `recipient_phone`, `delivery_context`, `process_delivery`, `submit`, `track_delivery` |
| CL | `backend/app/services/whatsapp_client.py`: `WhatsAppClient.envelope`, `submit`, `request_status`, `message_status` |
| RT | `backend/app/api/routes/rent.py`: invoice, reminder, payment-report, verification and payment routes |
| PO | `backend/app/services/rent_payment_operations.py`: `apply_rent_payment`, `finish_rent_payment`, `recover_rent_payments` |
| CFG | `backend/app/schemas/organization.py:WhatsAppRentNotifications`; `backend/app/api/routes/whatsapp.py:verify_integration`, `configure_recipient`; `backend/app/services/whatsapp_credentials.py` |
| TW | `backend/tests/test_whatsapp.py` |
| TK | `backend/tests/test_whatsapp_credentials.py` |

Use the two supplied DOCX guides for central Modern Branded design, template save/publication/approval, workflow publishing and application/tenant association. No IDs or UI availability are assumed here.

## 2. Exact current envelope, field dictionary and common rules

### 2.1 Wire envelope

Current code builds exactly this structure, with `data` defined separately for each event in section 3:

```text
{
  "external_tenant_id": mapping["external_tenant_id"],
  "event": mapping["events"][outbox_row["event"]],
  "recipient": resolved_current_phone,
  "data": { ...the event's fields below... }
}
```

This is an explanatory construction, not literal JSON. The complete fictional JSON examples below show actual shapes. The wire `event` is the **mapped central name**, which can differ from the exact local event name. Examples use identity mapping solely for configuration review.

Transport: `POST /events` under the guide's base URL `https://bot.skillscanjobs.site/api/v1/integrations`; server-held organization bearer key; stable `Idempotency-Key` header. The key is not a JSON field. `202` means queued acceptance, not delivered. Do not copy workflow/template/button IDs into HousingApp.

Envelope required fields: `external_tenant_id:string`, `event:string`, `recipient:string` (authorized E.164), `data:object`. No optional envelope fields are currently generated. Assigned external tenant is read from the integration mapping; new encrypted-key onboarding currently uses the organization's Client Code, so confirm that it matches the central assignment.

### 2.2 All current business fields and types

**S** = the six scope/display fields below. **I** = the five invoice fields below. Section 3 gives the complete required field set for each event by combining these groups; no nesting is implied.

| Group | Exact JSON field | Type / format expected by current local mapping | Actual source |
|---|---|---|---|
| S | `organization_id` | string | Outbox/source `organization_id`; linked to `organizations._id` |
| S | `organization_name` | string | Joined `organizations.name` at dispatch |
| S | `property_id` | string | Invoice/outbox property ID, scoped to organization |
| S | `property_name` | string | Joined `properties.name` at dispatch |
| S | `unit_id` | string | Invoice/outbox unit ID, validated against property |
| S | `unit_label` | string | Joined `units.unit_number`, or `room_number + ' / ' + bed_number` when both truthy |
| I | `invoice_id` | string | Outbox `source_id` = string invoice `_id` |
| I | `invoice_number` | string | `rent_invoices.invoice_number` |
| I | `billing_month` | string, normally `YYYY-MM` | `rent_invoices.billing_month`; confirmation uses `payments.billing_month` |
| I | `due_date` | string, intended `YYYY-MM-DD` | `rent_invoices.due_date` |
| I | `pending_amount` | number | Current `rent_invoices.pending_amount`; **confirmation exception:** saved operation-result balance in intent `context.pending_amount` |
| Additional | `change` | string: `issued` or `revised` | Invoice event's local stage |
| Additional | `payment_id` | string | String `payments._id`, selected from intent `context.payment_id` |
| Additional | `amount` | number | Confirmation: `payments.amount`; review alert: `claimed_payment.amount` |
| Additional | `receipt_number` | string | `payments.receipt_number` |
| Additional | `resident_name` | string | Joined `tenants.full_name`, review alert only |
| Additional | `reported_at` | string, ISO datetime with timezone | `rent_invoices.claimed_payment.reported_at` |
| Additional | `reason` | string | `claimed_payment.rejection_reason` |
| Additional | `rejected_at` | string, ISO datetime with timezone | `claimed_payment.rejected_at` |

**Required versus actually emitted:** all fields listed for each event are expected-required by `EVENT_FIELDS` plus S; the optional set is empty for these eight events. However, PL `fields()` omits a copied field if its source is absent or `None`; DL can emit a null `unit_label` from incomplete inventory. There is no full per-payload JSON Schema validation locally. Thus “required” means the current intended contract for valid records, not an unconditional runtime guarantee for malformed/legacy data. Missing required data should be rejected centrally; do not make variables up or silently expand the contract to compensate. These eight events do not intentionally use nullable scope fields; the earlier assessment's unassigned portal/announcement and cleared move-out null cases are outside this scope.

No event here currently exports `tenant_id`, recipient role, local stage, idempotency key, current invoice status, total/paid amount, claim verification flag, currency, payment method/date/reference, payment URL, receipt URL, administrator phone, branding URL or workflow IDs. `resident_name` is present **only** on `rent.payment.review_required`. A field existing in MongoDB does not mean it is present in the outbound event.

### 2.3 Gates shared by all eight events

Before submitting, current DL requires:

- Global `WHATSAPP_DELIVERY_ENABLED=true`; organization exists, `settings.feature_whatsapp=true`, and status is `active` or missing/null (legacy allowance).
- Source invoice still exists in the same organization; current property/unit IDs match queued scope; property exists and has `whatsapp_enabled=true`; unit exists in that organization and belongs to the property.
- Resident source is invoice `tenant_id` → `tenants.phone`, with same-organization resident and `is_active` not false. Owner review source is `organizations.owner_user_id` → active owner `users.phone`; the primary owner can have a legacy missing/null user organization ID.
- Phone normalizes successfully and matches an enabled `whatsapp_recipients` record for organization + role + recipient ID + **current normalized phone**. This is an administrative consent assertion, not proof of OTP verification.
- Verified integration, resolvable key, external tenant and mapped event exist. Intent time (scheduled time for automatic reminders) must not precede `verified_at`.
- Non-scheduled events are suppressed after one day; automatic reminders instead expire after their scheduled local calendar day. Six send attempts maximum. Disabled global delivery leaves work queued rather than submitting it.
- Business-specific checks below pass. First HTTP attempt fingerprints the envelope; a later rebuilt envelope with a different hash is suppressed as `retry_payload_changed` rather than posted with the same key.

Current SHA-256 idempotency identity is `[organization_id, source_collection, source_id, local_event, stage, persisted_version, role, recipient_id]`. Automatic reminder version = due date; manual follow-up version = IST date; issue version = `issued`; revision version = persisted UUID; confirmation version = payment ID; review/rejection version = claim `reported_at`. Repeated processing of the same identity deduplicates. No central reminder timer should duplicate HousingApp's cadence.

### 2.4 Central defaults for all templates and workflows

Use tenant-owned Modern Branded templates with existing central organization logo/typography, compact image banner, readable body/footer and distinct notification colors. Branding comes from central configuration, not invented event variables. Variable notation `{{field}}` below means bind directly to `event.data.field`; central editor syntax may differ. Store stable button IDs only centrally and bind actual IDs to central branches.

Use the send mode and provider approval required for the authorized sender/session. Central publication alone is not Meta approval. Configure `external_event` trigger → schema validation → appropriate existing published template → send → optional button wait → actual button branch → response/end. Retain original event and authorized recipient context. No random active-workflow fallback, direct-send fallback or default incoming routing is required for these events.

Buttons are recommendations, subject to the actual template/provider mode. Use at most three in the proposed layouts. Section 4 defines which branches can operate now and which must remain disabled or provide generic guidance until approved read APIs exist. Original payload values are dispatch-time snapshots, never a promise of current state when clicked later.

## 3. Eight event configuration cards

Fictional JSON examples contain invented business IDs/names and explicit unprovisioned tenant/recipient placeholders. They are copy-ready **shape examples**, not live submission bodies. Replace only with approved scoped values for a separately authorized test. JSON object key order is immaterial.
### 3.1. `rent.reminder.upcoming`

**Exact local name:** `rent.reminder.upcoming`

**Business trigger:** EV schedule_daily(): configured upcoming.days before due_date, at that rule’s delivery_time or the organization default. Default: 3 days before at 09:00 IST; configurable in settings.whatsapp_rent_notifications.

**Recipient/source:** Resident: invoice tenant_id → same-organization tenants._id → tenants.phone.

**Required data fields:** S + I (11 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Invoice status must be pending/overdue/partially_paid, pending_amount > 0, and no active payment claim/under-review state. For an already queued automatic reminder, under review defers five minutes while its scheduled day remains valid; the scheduler does not create new reminders for under-review invoices. Due date and enabled policy must still match. Automatic reminders suppress if an owner_follow_up or issued-invoice notice was accepted in the preceding 12 hours. Different automatic stages are not mutually coalesced by this check. The upcoming switch must be enabled.

**Recommended central template:** Upcoming Fee Reminder · calm blue banner

**Template body / variable bindings:** {{organization_name}} — {{property_name}}, {{unit_label}}. Invoice {{invoice_number}} for {{billing_month}} has a pending amount of {{pending_amount}}, due {{due_date}}.

**Buttons:** View Fee Details; Payment Options; Contact Admin. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Bind S + I; send upcoming template once per logical request; no additional central timed reminder. Route replies according to section 4.

**Original versus live:** Original: property/unit, invoice number/month/due and pending amount. Live: current balance/status/fee breakdown, actual payment options and actual administrator contact.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.upcoming",
  "recipient": "<AUTHORIZED_RESIDENT_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "invoice_number": "INV-0001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

### 3.2. `rent.reminder.due_today`

**Exact local name:** `rent.reminder.due_today`

**Business trigger:** EV schedule_daily(): due_date equals today in IST and due_today delivery time has arrived. Default 09:00 IST; rule/default time configurable.

**Recipient/source:** Resident: invoice tenant_id → tenants.phone in the same organization.

**Required data fields:** S + I (11 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Invoice status must be pending/overdue/partially_paid, pending_amount > 0, and no active payment claim/under-review state. For an already queued automatic reminder, under review defers five minutes while its scheduled day remains valid; the scheduler does not create new reminders for under-review invoices. Due date and enabled policy must still match. Automatic reminders suppress if an owner_follow_up or issued-invoice notice was accepted in the preceding 12 hours. Different automatic stages are not mutually coalesced by this check. The due_today switch must be enabled.

**Recommended central template:** Fee Due Today · amber banner

**Template body / variable bindings:** {{organization_name}} — Invoice {{invoice_number}} for {{billing_month}} at {{property_name}}, {{unit_label}} is due today ({{due_date}}). Pending amount: {{pending_amount}}.

**Buttons:** View Fee Details; Check Balance; Payment Options. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Bind S + I; send due-today template. Do not start a recurring central cadence. Fee snapshot can be shown without an HTTP call; current data uses section 4.

**Original versus live:** Original: S + I snapshot. Live: latest balance/payment-review status, complete charges and verified payment instructions.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.due_today",
  "recipient": "<AUTHORIZED_RESIDENT_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "invoice_number": "INV-0001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

### 3.3. `rent.reminder.overdue`

**Exact local name:** `rent.reminder.overdue`

**Business trigger:** EV schedule_daily(): configured overdue.days after due_date at configured time. Default 2 days after at 09:00 IST. This is date-based; persisted invoice status may still be pending or partially_paid.

**Recipient/source:** Resident: invoice tenant_id → tenants.phone in the same organization.

**Required data fields:** S + I (11 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Invoice status must be pending/overdue/partially_paid, pending_amount > 0, and no active payment claim/under-review state. For an already queued automatic reminder, under review defers five minutes while its scheduled day remains valid; the scheduler does not create new reminders for under-review invoices. Due date and enabled policy must still match. Automatic reminders suppress if an owner_follow_up or issued-invoice notice was accepted in the preceding 12 hours. Different automatic stages are not mutually coalesced by this check. The overdue switch must be enabled. Do not require status=overdue exclusively; current producer deliberately accepts the other eligible statuses.

**Recommended central template:** Overdue Fee Reminder · restrained orange/red banner

**Template body / variable bindings:** {{organization_name}} — Invoice {{invoice_number}} for {{billing_month}} at {{property_name}}, {{unit_label}} was due {{due_date}}. Pending amount: {{pending_amount}}. Please check the latest balance before paying.

**Buttons:** View Fee Details; Check Balance; Contact Admin. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Bind S + I; send overdue template with respectful wording. Do not derive penalties, late fees or escalation rules absent from the payload.

**Original versus live:** Original: S + I snapshot. Live: current amount/status, charge breakdown or administrator phone. No penalty or payable-link field exists.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.overdue",
  "recipient": "<AUTHORIZED_RESIDENT_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "invoice_number": "INV-0001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

### 3.4. `rent.reminder.follow_up`

**Exact local name:** `rent.reminder.follow_up`

**Business trigger:** Two existing producers: (1) EV schedule_daily(), configured follow_up.days after due_date (default 5 days, 09:00 IST); (2) RT send_rent_reminders(), POST /api/v1/rent/remind, stage owner_follow_up. Both export exactly the same data fields.

**Recipient/source:** Resident: invoice tenant_id → tenants.phone in the same organization.

**Required data fields:** S + I (11 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Invoice status must be pending/overdue/partially_paid, pending_amount > 0, and no active payment claim/under-review state. For an already queued automatic reminder, under review defers five minutes while its scheduled day remains valid; the scheduler does not create new reminders for under-review invoices. Due date and enabled policy must still match. Automatic reminders suppress if an owner_follow_up or issued-invoice notice was accepted in the preceding 12 hours. Different automatic stages are not mutually coalesced by this check. For manual owner_follow_up, suppress if any enabled automatic reminder is scheduled for today, or any automatic rent reminder was accepted in the preceding 12 hours. Manual identity is one per invoice/resident/IST day. Manual dispatch also requires follow_up.enabled. custom_message affects the in-app notification only; it is not exported.

**Recommended central template:** Fee Payment Follow-up · amber banner

**Template body / variable bindings:** {{organization_name}} — A payment follow-up for invoice {{invoice_number}} ({{billing_month}}), {{property_name}}, {{unit_label}}. Pending amount: {{pending_amount}}; due date: {{due_date}}. Contact administration if you need assistance.

**Buttons:** View Fee Details; Payment Options; Contact Admin. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Use one generic follow-up workflow for both producers: the payload has no manual/scheduled marker. Do not require local stage or custom_message as a variable.

**Original versus live:** Original: S + I snapshot. Live: current balance, verified collection options and contact. Manual/scheduled origin cannot be determined from current event.data.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.reminder.follow_up",
  "recipient": "<AUTHORIZED_RESIDENT_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "invoice_number": "INV-0001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500
  }
}
```

### 3.5. `rent.invoice.updated`

**Exact local name:** `rent.invoice.updated`

**Business trigger:** RT create_single_invoice(): POST /api/v1/rent/invoices, tenant-linked insert emits issued. RT generate_monthly_rent(): POST /api/v1/rent/generate, new tenant-linked invoice with notify_tenants=true emits issued. RT update_invoice(): PATCH /api/v1/rent/invoices/{invoice_id}, changed pending_amount or due_date emits revised with persisted UUID version. Notes-only/status-only changes with unchanged amount/date do not emit this event.

**Recipient/source:** Resident: invoice tenant_id → tenants.phone in the same organization.

**Required data fields:** S + I + change:string (12 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Both variants suppress waived, under_review or payment_claimed invoices. Issued also requires reminder_eligible() and suppresses if a reminder row in queued/sending/retry/accepted has when within ±12 hours. Revised requires the saved intent due_date and pending_amount still equal the invoice and at least one previously accepted invoice/reminder for that invoice. Revised does not separately require positive pending_amount or an unpaid status: it can validly communicate a zero remaining balance. No separate invoice notification type switch exists.

**Recommended central template:** Invoice Available (issued, blue) / Invoice Revised (revised, violet)

**Template body / variable bindings:** Issued: {{organization_name}} — Invoice {{invoice_number}} for {{billing_month}} is available for {{property_name}}, {{unit_label}}. Pending amount: {{pending_amount}}. Due: {{due_date}}.

Revised: {{organization_name}} — Invoice {{invoice_number}} for {{billing_month}} has been revised. {{property_name}}, {{unit_label}}. Pending amount: {{pending_amount}}. Due: {{due_date}}.

**Buttons:** View Fee Details; Check Balance; Contact Admin. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Validate change enum [issued,revised]; branch to the corresponding existing published central template. Unknown change must fail validation. Do not apply a blanket pending_amount>0 condition to revised notices.

**Original versus live:** Original: S + I + change. Live: full charge breakdown, latest status, total/paid amounts and current balance. Neither a receipt nor invoice-download URL is provided.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.invoice.updated",
  "recipient": "<AUTHORIZED_RESIDENT_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "invoice_number": "INV-0001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500,
    "change": "issued"
  }
}
```

For a revision, the same exact keys are sent; `change` becomes `"revised"`, and due_date/pending_amount contain the then-current revision values. No revision number, old amount or old due date is exported.

### 3.6. `rent.payment.confirmed`

**Exact local name:** `rent.payment.confirmed`

**Business trigger:** RT record_payment(): POST /api/v1/rent/payments, or RT verify_payment_claim(): POST /api/v1/rent/invoices/{invoice_id}/verify-payment with approved=true. Both use PO apply_rent_payment() → finish_rent_payment(); recovered pending operations use the same path. Intent is appended after the payment record/receipt is durably materialized, not on a resident claim report.

**Recipient/source:** Resident: invoice tenant_id → tenants.phone; matching payment tenant_id/property_id/unit_id must equal invoice fields.

**Required data fields:** S + invoice_id:string + payment_id:string + billing_month:string + amount:number + receipt_number:string + pending_amount:number (12 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Durable same-organization payment exists, payment.invoice_id matches source invoice, tenant/property/unit match, and payment_confirmation=true. A pending claim never emits this confirmation. Current invoice need not still have the event’s post-payment balance: pending_amount is the saved operation-result snapshot. This allows two genuine partial payments to keep distinct confirmations. amount is a recorded payment, not a payment-gateway settlement assertion.

**Recommended central template:** Payment Recorded / Partial Payment Recorded · green/teal banner

**Template body / variable bindings:** {{organization_name}} — Payment of {{amount}} recorded for {{billing_month}} at {{property_name}}, {{unit_label}}. Receipt: {{receipt_number}}. Remaining balance immediately after this payment: {{pending_amount}}.

**Buttons:** Get Receipt; Check Balance; Contact Admin. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Optionally branch on pending_amount=0 versus >0 for invoice-cleared/partial wording. This says nothing about other invoices. Do not branch on verified/manual origin: that flag is absent. Get Receipt can repeat the receipt summary now; latest receipt detail/current balance needs section 4.

**Original versus live:** Original: scope/display, invoice/payment IDs, billing month, recorded amount, receipt number, historical post-payment balance. Live: payment_date/payment_method, latest balance, invoice number/due date, actual downloadable receipt. No receipt URL or verified flag exists.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.payment.confirmed",
  "recipient": "<AUTHORIZED_RESIDENT_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "payment_id": "000000000000000000000005",
    "billing_month": "2026-12",
    "amount": 2500,
    "receipt_number": "REC-0001",
    "pending_amount": 5000
  }
}
```

The sample is partial payment. For a payment clearing this invoice, the same exact keys are sent with `pending_amount:0` and the actual recorded amount/receipt/payment ID. This is not a claim that the resident has cleared every invoice.

### 3.7. `rent.payment.review_required`

**Exact local name:** `rent.payment.review_required`

**Business trigger:** RT report_tenant_payment(): POST /api/v1/rent/invoices/{invoice_id}/report-payment, new/current resident claim atomically sets under_review, payment_claimed=true and claimed_payment.status=pending_verification, and appends owner review intent. An identical already-pending claim returns without a new intent.

**Recipient/source:** Primary organization owner: organizations.owner_user_id → active users record with role owner → users.phone. The resident is not the recipient.

**Required data fields:** S + I + resident_name:string + amount:number + reported_at:string (14 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Invoice current claimed_payment.reported_at must equal intent reported_at; claim.status=pending_verification and invoice.status=under_review; joined resident must exist; owner consent/phone gates apply. Later approval/rejection/replaced claim suppresses stale review alerts. payment_confirmation switch does not control this event; there is no separate current review switch.

**Recommended central template:** Payment Review Required · owner-facing amber banner

**Template body / variable bindings:** {{organization_name}} — {{resident_name}} reported a payment of {{amount}} at {{reported_at}} for invoice {{invoice_number}} ({{billing_month}}), {{property_name}}, {{unit_label}}. Invoice pending amount: {{pending_amount}}. Review the claim in your authenticated HousingApp account.

**Buttons:** View Fee Details. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Send only the owner review template. View Fee Details may show the original invoice/claim snapshot, explicitly labeled as reported, or call the authorized owner read capability for current state. Do not add Approve/Reject payment buttons or invoke write APIs.

**Original versus live:** Original: S + I, resident_name, claimed amount/time. Live: latest claim status, payment method/reference/proof if explicitly authorized. No payment_id/receipt exists merely because a claim was reported.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.payment.review_required",
  "recipient": "<AUTHORIZED_OWNER_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "invoice_number": "INV-0001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500,
    "resident_name": "Example Resident",
    "amount": 2500,
    "reported_at": "2026-12-16T04:00:00+00:00"
  }
}
```

### 3.8. `rent.payment.not_verified`

**Exact local name:** `rent.payment.not_verified`

**Business trigger:** RT verify_payment_claim(): POST /api/v1/rent/invoices/{invoice_id}/verify-payment with approved=false rejects the matching pending claim and appends a resident intent. Invoice returns to partially_paid if previous paid_amount>0, otherwise pending. Repeating an already-settled rejection does not append another intent.

**Recipient/source:** Resident: invoice tenant_id → tenants.phone in the same organization.

**Required data fields:** S + I + reason:string + reported_at:string + rejected_at:string (14 fields). Types and sources: section 2.2.

**Optional data fields:** None in the current event contract. Do not add unrelated database fields.

**Eligibility/suppression:** All section 2.3 gates, plus: Current claim.reported_at equals intent reported_at; claim.status=rejected; current rejected_at equals intent rejected_at. A replaced/new claim suppresses the older rejection. No separate rejection type switch exists. Normal source, consent, mapping and one-day age gates still apply.

**Recommended central template:** Payment Verification Update · restrained red/amber banner

**Template body / variable bindings:** {{organization_name}} — The payment reported at {{reported_at}} for invoice {{invoice_number}} ({{billing_month}}), {{property_name}}, {{unit_label}} was not verified. Reason: {{reason}}. Verification update: {{rejected_at}}. Invoice pending amount: {{pending_amount}}.

**Buttons:** View Fee Details; Check Balance; Contact Admin. Central IDs and behavior only; availability rules in section 4.

**Expected workflow:** Send a customer-safe verification outcome; do not describe the claim as a recorded payment or refund. Bind the actual reason; review centrally for sensitive internal wording. Live lookup checks current state before responding.

**Original versus live:** Original: S + I and rejection reason/report/rejection times. Live: current claim state/balance, real administrator contact. No original claimed amount, payment_id, payment details or receipt URL is exported.

**Exact current payload shape, with fictional values:**

```json
{
  "external_tenant_id": "UNPROVISIONED_EXTERNAL_TENANT",
  "event": "rent.payment.not_verified",
  "recipient": "<AUTHORIZED_RESIDENT_E164>",
  "data": {
    "organization_id": "000000000000000000000001",
    "organization_name": "Example Residences",
    "property_id": "000000000000000000000002",
    "property_name": "Example Hostel",
    "unit_id": "000000000000000000000003",
    "unit_label": "201 / 2",
    "invoice_id": "000000000000000000000004",
    "invoice_number": "INV-0001",
    "billing_month": "2026-12",
    "due_date": "2026-12-20",
    "pending_amount": 7500,
    "reason": "The reported reference could not be matched. Please contact administration.",
    "reported_at": "2026-12-16T04:00:00+00:00",
    "rejected_at": "2026-12-16T05:00:00+00:00"
  }
}
```

## 4. Separate secured read-only business API specification

### 4.1 Minimum design: two read capabilities, no invented routes

**Not implemented:** there is no dedicated service-authenticated WhatsApp business lookup API in the inspected code. The capability labels below are specification labels, not endpoint names. Proposed HTTP method: GET. **Host, route paths, authentication headers and final request/response schemas remain unassigned pending approval.** Do not configure a central HTTP node with a guessed URL. Existing paths explicitly listed in section 4.3 are real browser-session APIs.

The minimum addition is two narrow projections over existing records, sharing one authentication/authorization layer:

| Proposed capability — NOT IMPLEMENTED | Input/context | Minimum actual response data | Buttons served |
|---|---|---|---|
| Invoice context read | Authenticated central application/external tenant, original central request ID, invoice ID; optional selection of an allowed projection | Current invoice fields and permitted scope display; optional configured public contact. Payment instructions only if an authoritative source is later approved. | View Fee Details, Check Balance, Payment Options, Contact Admin |
| Recorded receipt detail read | Same trusted execution context; payment ID bound to original invoice/recipient | Persisted payment/receipt fields and permitted property/unit display | Get Receipt |

Do not create a new ledger, payment processor, fee calculator or resident identity system. Scope Check Balance to the **original invoice**, which serves all eight events without needing resident ID in the payload. A resident-wide aggregate is optional future scope, not a phase-1 requirement.

### 4.2 Required security contract for both capabilities

- Use dedicated scoped machine authentication agreed with the central owner, such as short-lived audience-bound credentials over TLS. Exact mechanism is pending approval. Do not repurpose the outbound central API key as an inbound business credential, or share an owner browser JWT/password.
- Resolve authenticated external tenant → existing `whatsapp_integrations` organization. Require active organization and applicable notification/lookup permission. Enforce current property eligibility and consent policy; no lookup simply because a phone number was supplied.
- Bind the platform-supplied **original request ID** to the local accepted outbox row using request ID + organization. Validate row `source=rent_invoices`, event, `source_id`, `role`, `recipient_id` and the original execution recipient. A customer-typed ID/phone is not trusted context. This correlation is a proposed lookup protocol; central HTTP nodes must prove they can supply it. Do not add a fabricated `tenant_id` to existing outbound events.
- Re-read the scoped invoice and verify all organization/property/unit relationships. Resident row: invoice tenant must equal outbox resident. Owner review row: recipient must remain the authorized primary owner. Reject cross-organization and cross-resident substitutions, including same-organization records belonging to another resident.
- Receipt read: additionally verify payment `invoice_id`, `organization_id`, `tenant_id`, `property_id`, `unit_id`. For confirmation, bind `payment_id` to the row's saved `context.payment_id`. A future owner receipt lookup from a review event requires explicit authorization; reporting a claim does not itself create a payment or receipt.
- Require current normalized phone/consent matching for automated disclosures; define behavior for changed or revoked recipients. Do not require an active room assignment just to view an authorized former resident's own payment.
- Return an allowlisted projection, not raw MongoDB documents, `whatsapp_pending`, pending payment operations, credentials, proofs, internal notes or user accounts. Do not reuse route responses wholesale: `get_invoice()` exposes fields beyond these button needs.
- Use safe 401/403/404 responses, bounded results/timeouts, per-tenant limits, audit request/entity/decision identifiers and prevent cross-tenant response caching. Optional `as_of` is newly generated response metadata, not an existing outbound event field.
- If the request-to-recipient binding cannot be verified (including lost/unreconciled acceptance), fail closed. Return an unavailable response centrally; never guess a tenant or substitute static account data. Reads must not approve/reject payments, generate payment operations or alter notification settings.

### 4.3 Button-by-button behavior and reuse

| Button | Available from original event now | Current data to return via proposed capability | Existing API/service to reuse internally | Minimum addition / unavailable case |
|---|---|---|---|---|
| **View Fee Details** | Reminders/invoice/review/rejection: invoice number/month/due/pending and S; review also claimed amount/time/name. Confirmation has invoice/payment IDs and month, but no invoice number/due. | Invoice context projection: `invoice_number`, `billing_month`, `due_date`, `rent_amount`, `maintenance_amount`, `utility_amount`, `other_charges`, `discount`, `total_amount`, `paid_amount`, `pending_amount`, `status`; property/unit display. Owner review may also receive current claim `amount`, `reported_at`, `status` if authorized. | RT `GET /api/v1/rent/invoices/{invoice_id}` (`get_invoice`); `GET /api/v1/rent/invoices` (`list_invoices`); PL `scoped()` for organization-filtered reads | Add service auth, full ownership checks and narrow projection; no new business arithmetic. Until approved, show original available details as **“at notification time”**, never “current fee details.” |
| **Check Balance** | Invoice snapshot; confirmation is balance immediately after that payment. No resident-wide total. | Invoice context projection: current `pending_amount`, `paid_amount`, `total_amount`, `status`, `payment_claimed`; approved current claim status if needed. Explicitly label under_review as unverified, not paid. | Same invoice reads; EV `payment_under_review()` supplies consistent claim-state interpretation; PO is the authoritative writer, not a read handler | One scoped invoice read; do not sum a paginated invoice list. Optional resident-wide total later can reuse `list_invoices` summary logic, with approved inclusion rules and full resident filter. No additional balance store. |
| **Get Receipt** | Confirmation has `receipt_number`, `amount`, `billing_month`, `payment_id`; no receipt URL/date/method. | Recorded receipt detail: `receipt_number`, `amount`, `billing_month`, `payment_date`, `payment_method`, permitted display. Return `transaction_reference` only if explicitly required/authorized. No receipt for an unapproved claim. | RT `GET /api/v1/rent/payments` (`list_payments`) and invoice detail payment joins; PO `finish_rent_payment()` materializes payment/receipt. `frontend/src/utils/pdfReceipt.ts:generateRentReceiptPDF()` currently renders/downloads PDF in the browser. | Add a payment-ID-scoped read projection. **Minimum response is receipt details in WhatsApp**, not a PDF. If PDF download becomes mandatory, separately approve server rendering or authenticated portal access; there is no existing server receipt URL to map. Do not call PO write/recovery functions from GET. |
| **Payment Options** | No authoritative payee, payment link, bank details or collection instructions. | Invoice context can supply current due balance/status. Actual payment instructions must come from an approved authoritative organization/property configuration, which is not established by existing event data. | `PaymentMethod` in `backend/app/models/enums.py` and payment-report/record schemas identify recorded method categories; they do not prove accepted collection channels/payees. Tenant dashboard has a hardcoded UPI/QR instruction; it is not an authoritative integration source. | For initial central configuration use generic text: “Check the available payment options in your authenticated HousingApp account or contact administration.” Do not present placeholder QR/payee details as verified. If actual payee/link is required, approve verified per-organization configuration first; a read projection alone cannot create it. |
| **Contact Admin** | No administrator contact field. `organization_name` is not a contact address/phone. | Approved public phone from `properties.booking_contact_phone` and/or `organizations.contact_details.phone`, only when configured and approved for this support purpose. | `backend/app/api/routes/properties.py:get_property`, `GET /api/v1/properties/{property_id}`; `backend/app/schemas/property.py:PropertyBookingContact`; organization contact schema/read logic | Reuse configured contact fields via the invoice context projection; approve source/fallback order because booking contact may not be fee support. If absent/unapproved, say “Contact your property administration”; no guessed owner personal number or dummy phone. |

All proposed response business fields above exist in the cited records; they are **proposed API projections**, not extra fields in the current eight event payloads. Whether a nullable optional contact/claim field is omitted or explicitly marked unavailable belongs in the approved read-response schema. Do not return an invented phone, URL or empty payee to satisfy a required field.

### 4.4 Central button configuration before local approval

- **Can configure now from event context:** snapshot View Fee Details (except confirmation has only its smaller subset); Get Receipt as the existing receipt-number/payment summary; generic Payment Options and generic Contact Admin guidance. Label snapshot balances and do not claim current state.
- **Must wait for the proposed read capabilities:** “current” Check Balance, full current invoice details, current receipt details, actual public administrator contact. A disabled future branch is preferable to a fake HTTP URL; generic fallback text is acceptable if its label/content is clear.
- **Requires additional business configuration, not just an API:** actual collection destination/link. A PDF receipt is optional additional functionality. Neither should block configuring the eight base event notifications.
- Both capabilities return business JSON only; the central platform formats the response, routes actual button IDs, keeps conversation state and handles unavailable responses. These reads do not change the existing integration architecture.

## 5. Reliability review against current code and tests

### 5.1 Evidence level and existing protections

This is a static review of actual implementation and test assertions, not a new successful test run or deployed certification. TW `setup_db()` explicitly selects `propertyhub_whatsapp_test`, creates indexes and deletes outbox state; fixtures insert/delete other records. TK reuses those fixtures. The isolation is useful, but executing either suite would still modify database records, contrary to this task. No application imports/startup, database fixtures, live API calls or message dispatch were executed.

The following earlier concerns are already addressed in meaningful paths; do not classify them as blanket defects:

| Behavior confirmed in code / asserted by existing tests | Exact relevant tests | Limit of that evidence |
|---|---|---|
| Durable outbox fan-out deduplication, concurrent lease dispatch, identical unchanged retry body/key; Retry-After=75 seconds respected; aggregate delivery status recorded | TW `test_partial_payment_publisher_idempotency_retry_and_tracking` | Uses mocked central responses; does not cover lost acceptance, changed envelope or Retry-After over one hour |
| Current org/property/phone/mapping gates and property disablement between retries | TW `test_dispatch_rechecks_current_opt_in_and_mapping`, `test_retry_rechecks_property_after_transient_failure`, `test_cross_org_invoice_scope_is_rejected` | Cross-org invoice test corrupts property linkage then asserts dispatcher rejection; it does not prove all business write APIs validate every relationship |
| Claim report → owner review, rejection → resident, approved partial payment → confirmation | TW `test_claim_review_rejection_and_approved_partial_payment` | Not provider delivery evidence; no live secure button API |
| Automatic reminder dedupe and under-review deferral; current partial balance used when deferred **before first send**, paid balance suppresses later reminders | TW `test_scheduled_reminders_are_idempotent_and_rechecked`, `test_due_reminder_resumes_with_current_partial_balance_and_stops_after_payment` | Does not prove safe replay after a prior POST with an unknown outcome |
| 09:00 IST configurable schedules, per-stage offsets/times/enables, inherited property settings, original key retained on unsent schedule change, startup worker scheduling without HTTP traffic | TW `test_default_schedule_initiates_at_nine_ist_once`, `test_org_overrides_inherit_in_buildings_respect_type_and_reuse_key`, `test_background_worker_initiates_without_any_http_requests`, `test_live_type_switch_disables_a_queued_reminder` | Rent timing is **already configurable**. No outage-past-day catch-up assertion |
| Payment confirmation switch enforced after payment is saved | TW `test_payment_confirmation_toggle_blocks_even_after_payment_is_saved` | Disabling after central acceptance cannot recall a message |
| Manual keyed payment retries and repeated approval generate one payment/receipt/confirmation; interrupted operation recovered; distinct partial payments remain separate | TW `test_recorded_payment_api_retries_keep_one_receipt_and_notification`, `test_verified_payment_api_retries_keep_one_receipt_and_notification`, `test_worker_recovers_payment_after_interrupted_owner_request`, `test_concurrent_distinct_partial_payments_remain_separate` | Manual backend payment Idempotency-Key remains optional; keyless repeated business requests are not the same guarantee |
| Mapping verification/reset, scope-specific history and forbidden role operations | TW `test_mapping_verification_checks_discovery_and_resets_on_edit`, `test_org_mapping_uniqueness_and_history_isolation`, `test_platform_discovery_and_message_tracking_contract` | Discovery test checks one unsupported required field, not complete JSON Schema conformance; direct message-status test starts with a supplied ID |
| Encrypted credential storage/tenant binding, no secret echo, invalid key/tenant rejection, preservation/rotation and legacy mappings | TK `test_create_checks_client_code_and_stores_only_ciphertext`, `test_invalid_key_or_wrong_tenant_cannot_enable_org`, `test_edit_preserves_key_on_unrelated_save_disable_and_rotates_only_after_validation`, `test_legacy_environment_key_uses_existing_mapping_without_reentry`, `test_encrypted_credential_is_inherited_but_delivery_checks_global_and_org_flags` | Mock status APIs validate intended behavior; assigned central Client Code equivalence and production key recovery are external dependencies |

### 5.2 Confirmed defects / implementation shortfalls

“Confirmed” here means directly demonstrable from current code, not that a production incident has been observed. Each item states the bounded condition; uncovered failure is not inferred merely from absence of a test.

| ID | Confirmed behavior and consequence | Code / existing test boundary | Minimum action to consider after approval |
|---|---|---|---|
| D1 | A central Retry-After greater than 3600 seconds is shortened by `min(3600, max(backoff, retry_after))`, allowing retry before the server permits it. | DL `submit`; TW tests 75 seconds only | Respect Retry-After as a not-before lower bound outside the normal backoff cap |
| D2 | A prior attempted event whose rebuilt envelope changes is marked suppressed (`retry_payload_changed`); original envelope is not persisted for replay. If the first request timed out after central acceptance, local suppressed/failed does not establish unsent. | DL `process_delivery`; EV stores intent, not first-submit envelope. TW unchanged-body replay and pre-first-send deferred balance tests do not cover this path | Persist exact first-submit envelope and represent uncertainty/reconciliation explicitly; preserve current eligibility recheck and never change key blindly |
| D3 | Request polling silently ceases after accepted_at becomes older than seven days without assigning an explicit tracking-expired/unknown outcome. | DL `track_delivery` query; no corresponding expiry assertion in TW | Record bounded reconciliation timeout/unknown status and operator visibility |
| D4 | Mapping edit/key rotation resets verified; polling requires a verified current mapping. Already accepted requests therefore stop reconciling until reverified; later verified_at also suppresses older unsent events. | CFG, DL. TK rotation test explicitly asserts verified=false; it does not exercise accepted tracking across rotation | Preserve authorized historical tracking independently of new-dispatch verification; expose intentional stale/backfill policy |
| D5 | The request parser discards execution_status, callback_status, correlation_id and structured errors even if returned. Normal event submit/request-status parsing does not populate a message ID. | CL `Submission`, `submit`, `request_status`; TW request tracking proves only aggregate fields; message-status test supplies its own ID | Map only confirmed API fields, store lifecycle dimensions separately; label current tracking as request aggregate |
| D6 | Mapping verification is not complete payload/schema validation: top-level name/type checks ignore enum/format/bounds; an empty input_schema can pass. PL can omit source-null required fields. | EV `incompatible_mapping`; CFG `verify_integration`; TW verification tests only required-field compatibility | Central validation must enforce the approved contract; local full validation can be added after approval without rebuilding the integration |
| D7 | Owner reminder “sent” count is in-app notification/intent count, not accepted/delivered WhatsApp count; current UI reports reminders sent. | RT `send_rent_reminders`; `frontend/src/pages/owner/RentPage.tsx`, `InvoiceDetailModal.tsx` | Use created/queued wording and existing delivery history for actual outcomes |

D2 deliberately does not claim that **every** partial-balance change loses a notification: before the first POST, current data is rebuilt, and the deferred-balance test asserts this works. D5 does not claim that aggregate delivery tracking is broken: the existing request-status test explicitly covers it. D6's malformed-record risk is code-demonstrable, but actual missing production fields remain unverified.

### 5.3 Unverified concerns, known constraints and policy choices

| Concern / constraint | What is established | What remains unverified / decision needed |
|---|---|---|
| Central response/schema mismatch | CL/CFG assume success/events/event_name/pinned_version/input_schema and nested request shapes | Current approved OpenAPI and deployed behavior were not fetched. This is a contract dependency, not a proven central incompatibility |
| Lost 202, six-attempt exhaustion, process crash after central acceptance | Retry/key and lease code exist; a timeout may leave acceptance unknown; D2 explains changed-payload consequence | No reviewed test simulates central accepting then losing the response, or full lease/crash recovery. Do not claim observed duplicates |
| Missing request/message linkage | Current normal parser does not populate message IDs (D5) | Whether the current central request schema actually supplies message IDs is unverified; no schema extension should be invented |
| Missed scheduled day | EV selects exact date offsets for today; DL rejects past scheduled days | Cross-day catch-up is absent, but whether reminders should catch up is a business policy. Test outage behavior after policy approval |
| Malformed discovery/response and missing source-field exceptions | Some nested type/key assumptions can escape handled PlatformError and leave a lease to expire | Affected real payloads/records and incident frequency unknown; add contract-failure tests against approved shapes |
| Client Code equals assigned external tenant ID | Encrypted onboarding enforces this, tested in TK; legacy mappings can use another assigned ID | Confirm central provisioning. This assumption is not itself a defect when provisioning matches |
| Consent provenance/opt-out | Admin enable/current-phone match is implemented and tested; capture wording/evidence and central opt-out sync are absent | Policy requirements and deployed central opt-out behavior need agreement. No evidence that existing recipients lack consent |
| Paid/under-review state changes after central acceptance | Local recheck happens before POST, not before every central workflow node | Agree cancellation/pre-delivery checks centrally; accepted-message recall cannot be promised |
| Multiple web-process workers and capacity | Startup creates per-process workers; atomic leases and deterministic keys mitigate duplication | Deployment process count, backlog/volume and throughput are unmeasured; dedicated worker migration is not automatically required |
| Source data quality/currency/contact availability | Current eight events have no currency/contact/payee/link fields; source records were not queried | Confirm allowed currency formatting and contact publication policy; no production defect asserted from missing inspection |
| Rent coalescing/manual frequency | Current code intentionally suppresses some near-time issuance/manual/automatic notices and dedupes manual follow-up per day | Approve the 12-hour window/day policy; overlapping automatic stages are not guaranteed mutually suppressed |
| Keyless manual payment requests | RT allows no Idempotency-Key; PO then allocates a new operation ID | Intended browser client supplies stable keys; other callers unknown. Require keys if desired rather than asserting all retries duplicate |

### 5.4 Optional future enhancements; not prerequisites for configuring base events

Signed delivery callbacks and cancellation only after their approved contracts; one supervised dedicated worker if capacity warrants; jitter/operational backoff tuning; richer consent history/self-service controls; encryption-key versioned rotation support; configurable coalescing/catch-up/timezone policies; resident-wide balance; server PDF receipt access; actual payment destination/provider integration. Some become required if the approved business policy demands them, but they must not be presented as already implemented or silently expanded into this configuration task.

Agreement/booking/transfer/portal null-field cases and other non-fee modules in the broad assessment are excluded from the eight event contracts. No new local event names or producers are proposed here.

## 6. Copy-ready central configuration instructions

> Configure the selected existing HousingApp application and authorized tenant using the eight exact local event names in section 3, mapped to approved central names. For each data schema use exactly its listed required fields and types from section 2.2; optional fields are empty. Do not require tenant_id, resident_name except on review_required, currency, contact, payment/receipt URLs, local stage or workflow IDs. Use additionalProperties=false if supported by the approved contract. Validate valid-record samples and reject missing/wrong-type fields.
>
> Create or reuse tenant-owned Modern Branded templates matching each card's purpose and body. Bind placeholders only to event.data fields explicitly listed for that card. Keep tenant branding centrally configured. Save/reopen, publish and check the applicable provider approval separately.
>
> Publish/activate external-event workflows and explicitly map each event to its intended version. Invoice updated branches on change=issued/revised. Payment confirmed may branch on the post-payment pending_amount, but must not claim resident-wide clearance or distinguish manual/verified origin from an absent flag. Payment review goes to the owner selected by HousingApp and never performs verification writes. Preserve original context and route actual button IDs centrally.
>
> Configure snapshot/generic button responses as section 4 permits. Do not attach HTTP nodes to guessed business URLs. Current-data branches wait for the approved secured read capabilities and their verified deployment. Never invent payment destinations, receipt links or admin phones. Return a clear unavailable response if data or authorization is absent.
>
> Verify authorized discovery and exact input_schema compatibility. Simulate all eight events, issued/revised and partial/full variants, missing fields, stale/changed claim context, and all configured branches. Record blockers. Simulation and 202 acceptance do not establish provider delivery. No messages or HousingApp changes are authorized by this specification alone.

Review before configuring: central event names/schema; assigned external tenant; provider approval/sender; snapshot versus live button labels; customer-safe rejection reason; permitted currency display; owner/resident context binding; configured contact publication; and any approved reliability fixes. Existing credentials, notification policies and event mappings remain unchanged by this document.

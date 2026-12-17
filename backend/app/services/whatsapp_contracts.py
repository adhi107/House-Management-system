"""Local business data contracts; central schemas are discovered, never invented."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import re

from jsonschema import FormatChecker
from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for

from app.services.whatsapp_events import EVENT_FIELDS, SCOPE_FIELDS, DISPLAY_FIELDS, incompatible_mapping


EVENT_CATEGORIES = (
    "Rent and payments",
    "Booking",
    "Resident onboarding",
    "Occupancy",
    "Maintenance",
    "Agreements",
    "Announcements",
)

EVENT_CATALOG_META = {
    "rent.reminder.upcoming": {
        "category": "Rent and payments",
        "label": "Upcoming rent reminder",
        "description": "Sent before an invoice due date when balance is pending.",
        "execution_mode": "scheduled",
        "schedule_key": "upcoming",
        "has_days_offset": True,
        "offset_label": "Days before due date",
    },
    "rent.reminder.due_today": {
        "category": "Rent and payments",
        "label": "Due today reminder",
        "description": "Sent on the invoice due date when balance is pending.",
        "execution_mode": "scheduled",
        "schedule_key": "due_today",
        "has_days_offset": False,
        "offset_label": "On the due date",
    },
    "rent.reminder.overdue": {
        "category": "Rent and payments",
        "label": "Overdue rent reminder",
        "description": "Sent after the due date when an invoice remains unpaid.",
        "execution_mode": "scheduled",
        "schedule_key": "overdue",
        "has_days_offset": True,
        "offset_label": "Days after due date",
    },
    "rent.reminder.follow_up": {
        "category": "Rent and payments",
        "label": "Payment follow-up reminder",
        "description": "Sent as a follow-up after an overdue invoice remains unpaid.",
        "execution_mode": "scheduled",
        "schedule_key": "follow_up",
        "has_days_offset": True,
        "offset_label": "Days after due date",
    },
    "rent.invoice.updated": {
        "category": "Rent and payments",
        "label": "Rent invoice issued or revised",
        "description": "Sent immediately when a rent invoice is issued or revised.",
        "execution_mode": "immediate",
    },
    "rent.payment.confirmed": {
        "category": "Rent and payments",
        "label": "Rent payment confirmed",
        "description": "Sent immediately after a recorded or verified rent payment.",
        "execution_mode": "immediate",
    },
    "rent.payment.review_required": {
        "category": "Rent and payments",
        "label": "Payment claim review required",
        "description": "Sent immediately to the owner when a resident reports a payment.",
        "execution_mode": "immediate",
    },
    "rent.payment.not_verified": {
        "category": "Rent and payments",
        "label": "Payment claim not verified",
        "description": "Sent immediately to the resident when a reported payment is rejected.",
        "execution_mode": "immediate",
    },
    "booking.action_required": {
        "category": "Booking",
        "label": "Booking action required",
        "description": "Sent immediately to the owner when a booking needs review or assignment.",
        "execution_mode": "immediate",
    },
    "booking.status_changed": {
        "category": "Booking",
        "label": "Booking status changed",
        "description": "Sent immediately to the applicant on booking confirmation, expiry, or rejection.",
        "execution_mode": "immediate",
    },
    "portal.access_ready": {
        "category": "Resident onboarding",
        "label": "Resident portal access ready",
        "description": "Sent immediately when resident portal login access is provisioned.",
        "execution_mode": "immediate",
    },
    "occupancy.updated": {
        "category": "Occupancy",
        "label": "Occupancy & room transfer updated",
        "description": "Sent immediately on move-in assignment, room transfer, or vacate updates.",
        "execution_mode": "immediate",
    },
    "maintenance.review_required": {
        "category": "Maintenance",
        "label": "Maintenance review required",
        "description": "Sent immediately to the owner when a maintenance request is submitted.",
        "execution_mode": "immediate",
    },
    "maintenance.status_changed": {
        "category": "Maintenance",
        "label": "Maintenance status changed",
        "description": "Sent immediately to the resident when maintenance ticket status updates.",
        "execution_mode": "immediate",
    },
    "agreement.updated": {
        "category": "Agreements",
        "label": "Rental agreement updated",
        "description": "Sent on agreement issuance, updates, and 30-day expiry notices.",
        "execution_mode": "immediate",
    },
    "announcement.published": {
        "category": "Announcements",
        "label": "Announcement published",
        "description": "Sent immediately when an owner publishes an announcement with WhatsApp enabled.",
        "execution_mode": "immediate",
    },
}


DATE_FIELDS = {"due_date", "joining_date", "effective_date", "planned_vacate_date", "vacated_date", "start_date", "end_date", "move_in_date"}
DATETIME_FIELDS = {"reported_at", "rejected_at", "hold_until"}
FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=(ValueError, TypeError))
def timezone_datetime(value):
    # jsonschema's optional RFC3339 extra is not a mandatory runtime dependency.
    if not isinstance(value, str):
        return True
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})", value):
        return False
    return datetime.fromisoformat(value.upper()).tzinfo is not None


def local_schema(event):
    required, conditional = EVENT_FIELDS[event]
    required = set(required) | SCOPE_FIELDS | DISPLAY_FIELDS
    if event in ("portal.access_ready", "announcement.published"):
        required -= {"property_id", "unit_id", "property_name", "unit_label"}
    properties = {}
    for field in required | conditional | SCOPE_FIELDS | DISPLAY_FIELDS:
        rule = {"type": "number"} if field in ("amount", "pending_amount") else {"type": "string"}
        if field in DATE_FIELDS:
            rule["format"] = "date"
        if field in DATETIME_FIELDS:
            rule["format"] = "date-time"
        if field == "billing_month":
            rule["pattern"] = r"^\d{4}-(0[1-9]|1[0-2])$"
        if field == "planned_vacate_date":
            rule["type"] = ["string", "null"]
        properties[field] = rule
    if event == "rent.invoice.updated":
        properties["change"]["enum"] = ["issued", "revised"]
    return {"type": "object", "properties": properties, "required": sorted(required), "additionalProperties": False}


def checked_schema(schema):
    """Reject absent/invalid schemas and network references before validation."""
    if not isinstance(schema, dict) or not schema or len(json.dumps(schema, allow_nan=False)) > 65536:
        raise ValueError("Missing or invalid event schema")
    def visit(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in ("$ref", "$dynamicRef") and (not isinstance(child, str) or not child.startswith("#")):
                    raise ValueError("Remote schema references are not supported")
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(schema)
    try:
        validator_for(schema).check_schema(schema)
    except (SchemaError, TypeError, RecursionError) as error:
        raise ValueError("Invalid event schema") from error
    return schema


def validate_data(event, data, remote_schema=None):
    """Return field paths only, never provider text or customer values."""
    try:
        if len(json.dumps(data, allow_nan=False).encode()) > 32768:
            return ["$data"]
    except (ValueError, TypeError):
        return ["$data"]
    schemas = [local_schema(event)]
    if remote_schema is not None:
        schemas.append(checked_schema(remote_schema))
    errors = set()
    for schema in schemas:
        validator = validator_for(schema)(schema, format_checker=FORMATS)
        try:
            for error in validator.iter_errors(data):
                errors.add(".".join(map(str, error.absolute_path)) or "$data")
        except Exception as error:
            raise ValueError("Event schema cannot be evaluated") from error
    return sorted(errors)


PROPERTY_TYPE_LABELS = {
    "apartment": "Apartment",
    "villa": "Villa",
    "independent": "Independent House",
    "commercial": "Commercial",
    "pg": "PG",
    "hostel": "Hostel",
    "co_living": "Co-living",
    "gated": "Gated Community",
    "other": "Other",
}

PG_PROPERTY_TYPES = ("pg", "hostel", "co_living")

SUPPORTED_RECIPIENT_SOURCES = {
    "rent.reminder.upcoming": ("default", "tenant", "owner"),
    "rent.reminder.due_today": ("default", "tenant", "owner"),
    "rent.reminder.overdue": ("default", "tenant", "owner"),
    "rent.reminder.follow_up": ("default", "tenant", "owner"),
    "rent.invoice.updated": ("default", "tenant", "owner"),
    "rent.payment.confirmed": ("default", "tenant", "owner"),
    "rent.payment.review_required": ("default", "owner", "tenant"),
    "rent.payment.not_verified": ("default", "tenant", "owner"),
    "booking.action_required": ("default", "owner", "applicant"),
    "booking.status_changed": ("default", "applicant", "owner"),
    "portal.access_ready": ("default", "tenant", "owner"),
    "occupancy.updated": ("default", "tenant", "owner"),
    "maintenance.review_required": ("default", "owner", "tenant"),
    "maintenance.status_changed": ("default", "tenant", "owner"),
    "agreement.updated": ("default", "tenant", "owner"),
    "announcement.published": ("default", "tenant"),
}

DEFAULT_RECIPIENT_ROLE = {
    "rent.payment.review_required": "owner",
    "booking.action_required": "owner",
    "booking.status_changed": "applicant",
    "maintenance.review_required": "owner",
}

CANONICAL_IDENTIFIER_KEYS = (
    "canonical_event",
    "source_event",
    "source_event_name",
    "canonical_event_name",
)


def _f(
    category: str,
    label: str,
    field_type="string",
    *,
    fmt: str | None = None,
    property_types: tuple[str, ...] | None = None,
    recipient_sources: tuple[str, ...] | None = None,
    description: str = "",
) -> dict:
    return {
        "category": category,
        "label": label,
        "description": description or label,
        "type": field_type,
        "format": fmt,
        "property_types": list(property_types) if property_types else None,
        "recipient_sources": list(recipient_sources) if recipient_sources else None,
    }


BUSINESS_FIELD_DEFS: dict[str, dict] = {
    # Organization
    "organization_id": _f("Organization", "Organization ID", description="Unique identifier of the HousingApp organization"),
    "organization_name": _f("Organization", "Organization Name", description="Display name of the property management organization or hostel operator"),
    "organization_code": _f("Organization", "Organization Code", description="Short client/organization code"),
    "organization_phone": _f("Organization", "Organization Phone", description="Organization public contact phone number"),
    "organization_email": _f("Organization", "Organization Email", description="Organization contact email address"),
    "organization_city": _f("Organization", "Organization City", description="Primary city of the organization"),
    # Property
    "property_id": _f("Property", "Property ID", description="Unique identifier of the building or property"),
    "property_name": _f("Property", "Property / Hostel Name", description="Name of the PG, hostel, apartment building, or house"),
    "property_type": _f("Property", "Property Type Code", description="System property category code (pg, hostel, apartment, independent, villa, etc.)"),
    "property_type_label": _f("Property", "Property Type", description="Human-readable property type (PG, Hostel, Apartment, Independent House, Villa)"),
    "property_city": _f("Property", "Property City", description="City where the property is located"),
    "property_state": _f("Property", "Property State", description="State where the property is located"),
    "property_address": _f("Property", "Property Address", description="Street address of the property"),
    "booking_contact_phone": _f("Property", "Booking Contact Phone", description="Public booking/fee inquiry phone configured for this property"),
    # Room, Bed, Flat & Unit
    "unit_id": _f("Unit / Room / Bed", "Unit ID", description="Unique identifier of the flat, room, bed, or house unit"),
    "unit_label": _f("Unit / Room / Bed", "Flat / Room / Bed", description="Display label for the unit (e.g. '204 / 2' for PG bed or 'A-402' for apartment)"),
    "unit_number": _f("Unit / Room / Bed", "Flat / Unit Number", description="Flat, unit, or house number assigned in inventory"),
    "room_number": _f("Unit / Room / Bed", "Room Number", property_types=PG_PROPERTY_TYPES, description="Room number in a shared PG, hostel, or co-living property"),
    "bed_number": _f("Unit / Room / Bed", "Bed Number", property_types=PG_PROPERTY_TYPES, description="Bed number inside a shared room (PG / hostel / co-living only)"),
    "floor_number": _f("Unit / Room / Bed", "Floor Number", "number", description="Floor number of the unit or room"),
    "unit_type": _f("Unit / Room / Bed", "Room / Unit Type", description="Accommodation configuration such as Single Room, 2 Sharing, or 2 BHK Flat"),
    "unit_monthly_rent": _f("Unit / Room / Bed", "Unit Monthly Rent", "number", description="Standard configured monthly rent of the unit/bed"),
    "unit_maintenance_charge": _f("Unit / Room / Bed", "Unit Maintenance Charge", "number", description="Standard monthly maintenance fee configured on the unit"),
    "unit_security_deposit": _f("Unit / Room / Bed", "Unit Security Deposit", "number", description="Standard security deposit configured on the unit"),
    # Tenant
    "tenant_id": _f("Tenant", "Tenant ID", description="Unique identifier of the resident/tenant"),
    "tenant_name": _f("Tenant", "Tenant Name", description="Full name of the resident, student, customer, or renter"),
    "customer_name": _f("Tenant", "Customer Name", description="Display name of the resident, customer, or booking applicant"),
    "tenant_phone": _f("Tenant", "Tenant Phone", recipient_sources=("tenant", "owner"), description="Registered phone number of the tenant"),
    "tenant_email": _f("Tenant", "Tenant Email", recipient_sources=("tenant", "owner"), description="Email address of the tenant"),
    "tenant_occupation": _f("Tenant", "Tenant Occupation", description="Occupation or course details of the tenant"),
    "login_id": _f("Tenant", "Portal Login ID", description="Resident portal sign-in email/identifier"),
    # Owner & Applicant
    "owner_id": _f("Owner & Applicant", "Owner User ID", description="Unique user ID of the property owner"),
    "owner_name": _f("Owner & Applicant", "Owner Name", description="Full name of the property owner"),
    "owner_phone": _f("Owner & Applicant", "Owner Phone", recipient_sources=("owner",), description="Private contact phone of the property owner (owner notifications only)"),
    "owner_email": _f("Owner & Applicant", "Owner Email", recipient_sources=("owner",), description="Email of the property owner (owner notifications only)"),
    "applicant_name": _f("Owner & Applicant", "Booking Applicant Name", description="Full name of the prospective resident who submitted a booking"),
    "applicant_phone": _f("Owner & Applicant", "Booking Applicant Phone", recipient_sources=("owner", "applicant"), description="Phone number of the booking applicant"),
    "applicant_email": _f("Owner & Applicant", "Booking Applicant Email", recipient_sources=("owner", "applicant"), description="Email address of the booking applicant"),
    # Rent & Balances
    "pending_amount": _f("Rent & Balances", "Pending Rent", "number", description="Current unpaid balance still payable on this invoice (automatically reflects partial payments)"),
    "outstanding_amount": _f("Rent & Balances", "Outstanding Amount", "number", description="Current unpaid outstanding balance due on this invoice"),
    "rent_amount": _f("Rent & Balances", "Base Rent Amount", "number", description="Base monthly rent component before maintenance, utilities, or payments"),
    "maintenance_amount": _f("Rent & Balances", "Maintenance Amount", "number", description="Maintenance charge component billed on this invoice"),
    "utility_amount": _f("Rent & Balances", "Utility Charges", "number", description="Utility charge component billed on this invoice"),
    "other_charges": _f("Rent & Balances", "Other Charges", "number", description="Additional charge component on this invoice"),
    "discount": _f("Rent & Balances", "Discount", "number", description="Discount applied to this invoice"),
    "total_amount": _f("Rent & Balances", "Invoice Total", "number", description="Original full invoice amount billed before deducting payments"),
    "paid_amount": _f("Rent & Balances", "Amount Paid", "number", description="Cumulative amount already paid against this invoice"),
    "resident_outstanding_amount": _f("Rent & Balances", "Total Outstanding Balance", "number", description="Combined unpaid balance across all open invoices for this resident"),
    "monthly_rent": _f("Rent & Balances", "Monthly Rent", "number", description="Agreed monthly rent on the occupancy assignment, booking, or agreement"),
    "maintenance_charge": _f("Rent & Balances", "Monthly Maintenance Charge", "number", description="Agreed monthly maintenance charge on the assignment or booking"),
    "security_deposit": _f("Rent & Balances", "Security Deposit", "number", description="Security deposit on the assignment, booking, or rental agreement"),
    "rent_due_day": _f("Rent & Balances", "Rent Due Day", "number", description="Day of month when monthly rent is due (1-28)"),
    # Invoice & Billing
    "invoice_id": _f("Invoice & Billing", "Invoice ID", description="Unique identifier of the rent invoice"),
    "invoice_number": _f("Invoice & Billing", "Invoice Number", description="Human-readable invoice reference number (e.g. INV-0001)"),
    "billing_month": _f("Invoice & Billing", "Billing Month", description="Billing month period in YYYY-MM format"),
    "due_date": _f("Invoice & Billing", "Rent Due Date", fmt="date", description="Calendar due date of the rent invoice (YYYY-MM-DD)"),
    "invoice_status": _f("Invoice & Billing", "Invoice Status", description="Current status of the invoice (pending, partially_paid, overdue, paid, under_review)"),
    "invoice_notes": _f("Invoice & Billing", "Invoice Notes", description="Optional notes attached to the rent invoice"),
    "change": _f("Invoice & Billing", "Change Type", description="Specific transition stage such as issued, revised, assigned, vacated, or ending_soon"),
    # Payment & Receipt
    "payment_id": _f("Payment & Receipt", "Payment ID", description="Unique identifier of the recorded payment"),
    "receipt_number": _f("Payment & Receipt", "Receipt Number", description="Payment receipt reference number (e.g. REC-0001)"),
    "amount": _f("Payment & Receipt", "Payment Amount", "number", description="Actual payment amount received or claimed in this transaction (not unpaid balance)"),
    "payment_method": _f("Payment & Receipt", "Payment Method", description="Payment mode used (cash, upi, bank_transfer, card, cheque, other)"),
    "payment_date": _f("Payment & Receipt", "Payment Date", fmt="date", description="Date when the payment was made or recorded"),
    "transaction_reference": _f("Payment & Receipt", "Transaction Reference", description="UTR, UPI, or bank transaction reference number"),
    "payment_notes": _f("Payment & Receipt", "Payment Notes", description="Notes recorded with the payment"),
    "resident_name": _f("Payment & Receipt", "Claiming Resident Name", description="Name of the resident who submitted a payment claim for review"),
    "reported_at": _f("Payment & Receipt", "Payment Reported At", fmt="date-time", description="Timestamp when the resident reported the payment claim"),
    "reason": _f("Payment & Receipt", "Rejection Reason", description="Reason given by the owner when rejecting a payment claim"),
    "rejected_at": _f("Payment & Receipt", "Claim Rejected At", fmt="date-time", description="Timestamp when the payment claim was rejected"),
    # Booking & Occupancy
    "booking_id": _f("Booking & Occupancy", "Booking ID", description="Unique identifier of the room/unit booking request"),
    "status": _f("Booking & Occupancy", "Status", description="Current lifecycle status of the booking, ticket, or agreement"),
    "move_in_date": _f("Booking & Occupancy", "Move-in Date", fmt="date", description="Requested or scheduled move-in date"),
    "hold_until": _f("Booking & Occupancy", "Booking Hold Until", fmt="date-time", description="Expiry timestamp for the booking hold"),
    "onboarded_tenant_id": _f("Booking & Occupancy", "Onboarded Tenant ID", description="Tenant ID created when a booking applicant is onboarded"),
    "assignment_id": _f("Booking & Occupancy", "Assignment ID", description="Unique identifier of the occupancy assignment"),
    "joining_date": _f("Booking & Occupancy", "Joining Date", fmt="date", description="Resident occupancy start/joining date"),
    "transfer_id": _f("Booking & Occupancy", "Room Transfer ID", description="Identifier of the scheduled or completed room transfer"),
    "effective_date": _f("Booking & Occupancy", "Transfer Effective Date", fmt="date", description="Effective date of a room/unit transfer"),
    "source_property_id": _f("Booking & Occupancy", "Previous Property ID", description="Origin property ID before room transfer"),
    "source_unit_id": _f("Booking & Occupancy", "Previous Unit ID", description="Origin unit ID before room transfer"),
    "source_property_name": _f("Booking & Occupancy", "Previous Property Name", description="Origin property name before room transfer"),
    "source_unit_label": _f("Booking & Occupancy", "Previous Unit Label", description="Origin room/unit label before room transfer"),
    "planned_vacate_date": _f("Booking & Occupancy", "Planned Vacate Date", ["string", "null"], fmt="date", description="Scheduled move-out notice date or null when cleared"),
    "vacated_date": _f("Booking & Occupancy", "Vacated Date", fmt="date", description="Actual vacated date when occupancy ended"),
    # Maintenance
    "request_id": _f("Maintenance", "Request ID", description="Unique identifier of the maintenance request"),
    "request_number": _f("Maintenance", "Ticket Number", description="Maintenance ticket number (e.g. MR-0001)"),
    "priority": _f("Maintenance", "Priority", description="Ticket priority level (low, medium, high, urgent)"),
    "category": _f("Maintenance", "Maintenance Category", description="Maintenance issue category (plumbing, electrical, water, ac, cleaning, etc.)"),
    "maintenance_title": _f("Maintenance", "Ticket Title", description="Short title/summary of the maintenance request"),
    "maintenance_description": _f("Maintenance", "Ticket Description", description="Detailed description of the maintenance issue"),
    "maintenance_notes": _f("Maintenance", "Ticket Notes", description="Resolution or update notes on the maintenance request"),
    "assigned_to": _f("Maintenance", "Assigned Staff", description="Technician or staff member assigned to the ticket"),
    # Agreements & Announcements
    "agreement_id": _f("Agreements & Announcements", "Agreement ID", description="Unique identifier of the rental agreement"),
    "agreement_number": _f("Agreements & Announcements", "Agreement Number", description="Rental agreement reference number (e.g. AGR-0001)"),
    "start_date": _f("Agreements & Announcements", "Agreement Start Date", fmt="date", description="Rental agreement start date"),
    "end_date": _f("Agreements & Announcements", "Agreement End Date", fmt="date", description="Rental agreement end/expiry date"),
    "announcement_id": _f("Agreements & Announcements", "Announcement ID", description="Unique identifier of the announcement"),
    "title": _f("Agreements & Announcements", "Announcement Title", description="Subject/headline of the announcement"),
    "message": _f("Agreements & Announcements", "Announcement Message", description="Full body text of the announcement"),
    "target": _f("Agreements & Announcements", "Announcement Target", description="Audience scope of the announcement (all, building, tenant)"),
}

_ORG_OPT = ("organization_code", "organization_phone", "organization_email", "organization_city")
_PROP_OPT = ("property_type", "property_type_label", "property_city", "property_state", "property_address", "booking_contact_phone")
_UNIT_OPT = ("unit_number", "room_number", "bed_number", "floor_number", "unit_type", "unit_monthly_rent", "unit_maintenance_charge", "unit_security_deposit")
_TENANT_REQ = ("tenant_id", "tenant_name", "customer_name")
_TENANT_OPT = ("tenant_phone", "tenant_email", "tenant_occupation")
_OWNER_OPT = ("owner_id", "owner_name", "owner_phone", "owner_email")
_INVOICE_BREAKDOWN_OPT = ("rent_amount", "maintenance_amount", "utility_amount", "other_charges", "discount", "total_amount", "paid_amount", "resident_outstanding_amount", "invoice_status", "invoice_notes")
_COMMON_SCOPE_REQ = ("organization_id", "organization_name", "property_id", "property_name", "unit_id", "unit_label")
_COMMON_SCOPE_OPT = _ORG_OPT + _PROP_OPT + _UNIT_OPT + _OWNER_OPT

_RENT_REMINDER_SPEC = {
    "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "invoice_id", "invoice_number", "billing_month", "due_date", "pending_amount", "outstanding_amount", "amount"),
    "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, *_INVOICE_BREAKDOWN_OPT),
}

TRIGGER_BUSINESS_FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    **{f"rent.reminder.{stage}": _RENT_REMINDER_SPEC for stage in ("upcoming", "due_today", "overdue", "follow_up")},
    "rent.invoice.updated": {
        "required": (*_RENT_REMINDER_SPEC["required"], "change"),
        "optional": _RENT_REMINDER_SPEC["optional"],
    },
    "rent.payment.confirmed": {
        "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "invoice_id", "payment_id", "billing_month", "amount", "receipt_number", "pending_amount", "outstanding_amount"),
        "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, "invoice_number", "due_date", *_INVOICE_BREAKDOWN_OPT, "payment_method", "payment_date", "transaction_reference", "payment_notes"),
    },
    "rent.payment.review_required": {
        "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "invoice_id", "invoice_number", "billing_month", "due_date", "pending_amount", "outstanding_amount", "resident_name", "amount", "reported_at"),
        "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, "payment_method", "payment_date", "transaction_reference"),
    },
    "rent.payment.not_verified": {
        "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "invoice_id", "invoice_number", "billing_month", "due_date", "pending_amount", "outstanding_amount", "reason", "reported_at", "rejected_at"),
        "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, *_INVOICE_BREAKDOWN_OPT, "amount", "payment_method", "transaction_reference"),
    },
    "booking.action_required": {
        "required": (*_COMMON_SCOPE_REQ, "booking_id", "status", "applicant_name", "customer_name", "move_in_date", "hold_until"),
        "optional": (*_COMMON_SCOPE_OPT, "applicant_phone", "applicant_email", "onboarded_tenant_id", "tenant_name", *_TENANT_OPT, "monthly_rent", "maintenance_charge", "security_deposit"),
    },
    "booking.status_changed": {
        "required": (*_COMMON_SCOPE_REQ, "booking_id", "status", "applicant_name", "customer_name", "move_in_date", "hold_until"),
        "optional": (*_COMMON_SCOPE_OPT, "applicant_phone", "applicant_email", "onboarded_tenant_id", "tenant_name", *_TENANT_OPT, "monthly_rent", "maintenance_charge", "security_deposit"),
    },
    "portal.access_ready": {
        "required": ("organization_id", "organization_name", *_TENANT_REQ, "login_id"),
        "optional": ("property_id", "property_name", "unit_id", "unit_label", *_COMMON_SCOPE_OPT, *_TENANT_OPT, "assignment_id", "joining_date", "booking_id", "applicant_name", "monthly_rent", "maintenance_charge", "security_deposit", "rent_due_day"),
    },
    "occupancy.updated": {
        "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "assignment_id", "change"),
        "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, "joining_date", "booking_id", "applicant_name", "transfer_id", "effective_date", "source_property_id", "source_unit_id", "source_property_name", "source_unit_label", "planned_vacate_date", "vacated_date", "monthly_rent", "maintenance_charge", "security_deposit", "rent_due_day"),
    },
    "maintenance.review_required": {
        "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "request_id", "request_number", "priority", "category", "status"),
        "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, "maintenance_title", "maintenance_description", "maintenance_notes", "assigned_to"),
    },
    "maintenance.status_changed": {
        "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "request_id", "request_number", "priority", "category", "status"),
        "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, "maintenance_title", "maintenance_description", "maintenance_notes", "assigned_to"),
    },
    "agreement.updated": {
        "required": (*_COMMON_SCOPE_REQ, *_TENANT_REQ, "agreement_id", "agreement_number", "start_date", "end_date", "status", "change"),
        "optional": (*_COMMON_SCOPE_OPT, *_TENANT_OPT, "monthly_rent", "security_deposit"),
    },
    "announcement.published": {
        "required": ("organization_id", "organization_name", *_TENANT_REQ, "announcement_id", "title", "message", "target"),
        "optional": ("property_id", "property_name", "unit_id", "unit_label", *_COMMON_SCOPE_OPT, *_TENANT_OPT),
    },
}


def supported_property_types_meta(property_types: list[str] | tuple[str, ...] | set[str] | None) -> list[dict]:
    items = []
    for pt in sorted({p for p in (property_types or ()) if isinstance(p, str) and p in PROPERTY_TYPE_LABELS}):
        items.append({"id": pt, "label": PROPERTY_TYPE_LABELS[pt]})
    return items


def effective_recipient_role(trigger: str, recipient_source: str | None) -> str:
    if recipient_source and recipient_source != "default":
        return recipient_source
    return DEFAULT_RECIPIENT_ROLE.get(trigger, "tenant")


def catalog(property_types: list[str] | tuple[str, ...] | set[str] | None = None):
    items = []
    for event in EVENT_FIELDS:
        meta = EVENT_CATALOG_META[event]
        schema = deepcopy(local_schema(event))
        items.append({
            "event_name": event,
            "input_schema": schema,
            "supported_recipient_sources": list(SUPPORTED_RECIPIENT_SOURCES[event]),
            "available_fields": trigger_available_fields(event, property_types=property_types),
            **meta,
        })
    return items


def _field_label(name: str) -> str:
    if name in BUSINESS_FIELD_DEFS:
        return BUSINESS_FIELD_DEFS[name]["label"]
    return name.replace("_", " ").title()


def schema_fingerprint(input_schema: dict | None) -> str:
    canonical = json.dumps(input_schema or {}, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def trigger_available_fields(
    trigger: str,
    *,
    property_types: list[str] | tuple[str, ...] | set[str] | None = None,
    recipient_source: str | None = None,
) -> list[dict]:
    if trigger not in EVENT_FIELDS:
        return []
    spec = TRIGGER_BUSINESS_FIELDS[trigger]
    required_set = set(spec["required"])
    all_names = list(dict.fromkeys([*spec["required"], *spec["optional"]]))
    org_prop_set = {pt for pt in (property_types or ()) if pt}
    role = effective_recipient_role(trigger, recipient_source) if recipient_source is not None else None
    supported_roles = set(SUPPORTED_RECIPIENT_SOURCES[trigger])

    items = []
    for name in sorted(all_names):
        meta = BUSINESS_FIELD_DEFS[name]
        prop_scope = meta["property_types"]
        if org_prop_set and prop_scope and not (org_prop_set & set(prop_scope)):
            continue
        rec_scope = meta["recipient_sources"]
        if rec_scope:
            if not (supported_roles & set(rec_scope)):
                continue
            if role is not None and role not in rec_scope:
                continue
        raw_type = meta["type"]
        fmt = meta["format"]
        items.append({
            "name": name,
            "label": meta["label"],
            "description": meta["description"],
            "category": meta["category"],
            "type": raw_type,
            "format": fmt,
            "guaranteed": name in required_set,
            "nullable": isinstance(raw_type, list) and "null" in raw_type,
            "property_types": prop_scope,
            "recipient_sources": rec_scope,
        })
    return items


def _valid_pinned_version(pinned_version) -> bool:
    if pinned_version is None:
        return True
    if isinstance(pinned_version, bool):
        return False
    if isinstance(pinned_version, int):
        return pinned_version >= 1
    if isinstance(pinned_version, str):
        return bool(pinned_version.strip())
    return False


def workflow_availability_error(remote_entry: dict | None) -> str | None:
    """Validate workflow availability metadata when supplied by central GET /events."""
    if not isinstance(remote_entry, dict):
        return None
    if remote_entry.get("enabled") is False:
        return "workflow_disabled"
    if remote_entry.get("workflow_active") is False:
        return "workflow_unavailable"
    wf_status = remote_entry.get("workflow_status")
    if wf_status is not None and wf_status not in ("published", "active"):
        return "workflow_unavailable"
    if "workflow_id" in remote_entry and not str(remote_entry.get("workflow_id") or "").strip():
        return "workflow_unavailable"
    if "workflow_name" in remote_entry and not str(remote_entry.get("workflow_name") or "").strip():
        return "workflow_unavailable"
    pinned_version = remote_entry.get("pinned_version")
    if not _valid_pinned_version(pinned_version):
        return "invalid_pinned_version"
    if "resolved_workflow_version" in remote_entry:
        resolved = remote_entry.get("resolved_workflow_version")
        if resolved is None or not _valid_pinned_version(resolved):
            return "workflow_unavailable"
    return None


def validate_mapped_data(data: dict, remote_schema: dict | None) -> list[str]:
    if not isinstance(data, dict):
        return ["$data"]
    try:
        if len(json.dumps(data, allow_nan=False).encode()) > 32768:
            return ["$data"]
    except (ValueError, TypeError):
        return ["$data"]
    if remote_schema is None:
        return []
    schema = checked_schema(remote_schema)
    validator = validator_for(schema)(schema, format_checker=FORMATS)
    errors = set()
    try:
        for error in validator.iter_errors(data):
            errors.add(".".join(map(str, error.absolute_path)) or "$data")
    except Exception as error:
        raise ValueError("Event schema cannot be evaluated") from error
    return sorted(errors)


def resolve_canonical_event(remote_entry: dict) -> tuple[str | None, str, str | None]:
    """Deterministically resolve a central GET /events entry to a HousingApp canonical event.

    Uses only exact canonical identifier matching (either an authoritative canonical/source
    event identifier exposed by the central platform or an exact event_name match).
    Never uses substring matching, fuzzy matching, alias tables, or AI guessing.
    """
    if not isinstance(remote_entry, dict):
        return None, "unresolved", "Malformed central event entry"
    for key in CANONICAL_IDENTIFIER_KEYS:
        raw_val = remote_entry.get(key)
        if isinstance(raw_val, str) and raw_val.strip():
            candidate = raw_val.strip()
            if candidate in EVENT_FIELDS:
                return candidate, "canonical_identifier", None
            return (
                None,
                "unresolved",
                f"Central canonical event identifier '{candidate}' ({key}) is not a supported HousingApp business event.",
            )
    event_name = remote_entry.get("event_name")
    if isinstance(event_name, str) and event_name in EVENT_FIELDS:
        return event_name, "exact", None
    return (
        None,
        "unresolved",
        f"Central event '{event_name}' does not match any supported HousingApp canonical event and exposes no authoritative canonical source event identifier.",
    )


def _schema_types(prop_schema: dict | None) -> set[str]:
    if not isinstance(prop_schema, dict):
        return set()
    raw = prop_schema.get("type")
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, list):
        return set(raw)
    return set()


def check_canonical_event_compatibility(
    canonical_event: str,
    remote_entry: dict | None,
    *,
    recipient_role: str | None = None,
) -> dict:
    """Validate central event availability, schema validity, and canonical field compatibility."""
    if canonical_event not in EVENT_FIELDS:
        return {
            "compatible": False,
            "status": "unsupported",
            "workflow_ready": False,
            "available": False,
            "workflow_error": None,
            "incompatible_fields": [],
            "errors": [f"Unsupported business event: {canonical_event}"],
            "schema_hash": None,
        }

    entry = remote_entry if isinstance(remote_entry, dict) else {}
    wf_error = workflow_availability_error(entry)
    enabled_flag = entry.get("enabled") is not False
    workflow_ready = wf_error is None
    available = enabled_flag and workflow_ready

    raw_schema = entry.get("input_schema")
    try:
        schema = checked_schema(raw_schema)
    except (ValueError, TypeError, RecursionError) as err:
        return {
            "compatible": False,
            "status": "workflow_unavailable" if wf_error else "incompatible",
            "workflow_ready": workflow_ready,
            "available": available,
            "workflow_error": wf_error,
            "incompatible_fields": ["$schema"] if not wf_error else ["pinned_version" if wf_error == "invalid_pinned_version" else "workflow"],
            "errors": [f"Central workflow is unavailable ({wf_error})"] if wf_error else [str(err)],
            "schema_hash": None,
        }

    s_hash = schema_fingerprint(schema)
    if wf_error:
        return {
            "compatible": False,
            "status": "workflow_unavailable",
            "workflow_ready": False,
            "available": available,
            "workflow_error": wf_error,
            "incompatible_fields": ["pinned_version" if wf_error == "invalid_pinned_version" else "workflow"],
            "errors": [f"Central workflow is unavailable ({wf_error})"],
            "schema_hash": s_hash,
        }

    role = recipient_role or DEFAULT_RECIPIENT_ROLE.get(canonical_event, "tenant")
    field_index = {
        f["name"]: f
        for f in trigger_available_fields(canonical_event, recipient_source=role)
    }
    properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = list(schema.get("required") or [])
    incompatible_fields: list[str] = []
    errors: list[str] = []

    for req_field in required:
        if req_field not in field_index:
            incompatible_fields.append(req_field)
            errors.append(
                f"Required central field '{req_field}' is not provided by HousingApp '{canonical_event}'."
            )
            continue
        src_meta = field_index[req_field]
        prop_schema = properties.get(req_field) if isinstance(properties.get(req_field), dict) else {}
        allowed_types = _schema_types(prop_schema)
        if not src_meta["guaranteed"]:
            if not (src_meta["nullable"] and "null" in allowed_types):
                incompatible_fields.append(req_field)
                errors.append(
                    f"Required central field '{req_field}' is conditional/optional on '{canonical_event}' and cannot be guaranteed."
                )

    for prop_name, prop_schema in properties.items():
        if prop_name not in field_index or not isinstance(prop_schema, dict):
            continue
        src_meta = field_index[prop_name]
        allowed_types = _schema_types(prop_schema)
        src_types = set(src_meta["type"]) if isinstance(src_meta["type"], list) else {src_meta["type"]}
        if allowed_types and not src_types.issubset(allowed_types):
            if prop_name not in incompatible_fields:
                incompatible_fields.append(prop_name)
            errors.append(
                f"Type mismatch on '{prop_name}': HousingApp provides {', '.join(sorted(src_types))}, central schema expects {', '.join(sorted(allowed_types))}."
            )
            continue
        expected_format = prop_schema.get("format")
        if expected_format in ("date", "date-time") and src_meta.get("format") != expected_format:
            if prop_name not in incompatible_fields:
                incompatible_fields.append(prop_name)
            errors.append(
                f"Format mismatch on '{prop_name}': central schema requires '{expected_format}' format."
            )
        if canonical_event == "rent.invoice.updated" and prop_name == "change":
            enum_vals = prop_schema.get("enum")
            if isinstance(enum_vals, list) and not ({"issued", "revised"} & set(enum_vals)):
                if prop_name not in incompatible_fields:
                    incompatible_fields.append(prop_name)
                errors.append("Enum mismatch on 'change': central schema does not accept 'issued' or 'revised'.")

    compatible = len(incompatible_fields) == 0 and len(errors) == 0
    return {
        "compatible": compatible,
        "status": "compatible" if compatible else "incompatible",
        "workflow_ready": True,
        "available": available,
        "workflow_error": None,
        "incompatible_fields": sorted(dict.fromkeys(incompatible_fields)),
        "errors": errors,
        "schema_hash": s_hash,
    }


def prepare_canonical_payload(
    canonical_event: str,
    canonical_data: dict,
    remote_schema: dict | None = None,
    *,
    recipient_role: str | None = None,
) -> tuple[dict, list[str]]:
    """Build and validate a canonical business payload against the discovered event schema.

    - Reuses canonical business fields only (never fabricates or substitutes missing values).
    - Omits optional absent fields cleanly while preserving intentional planned_vacate_date=None
      when permitted by the contract.
    - Respects additionalProperties:false by projecting strictly to declared central properties.
    """
    if canonical_event not in EVENT_FIELDS or not isinstance(canonical_data, dict):
        return {}, ["$data"]

    role = recipient_role or DEFAULT_RECIPIENT_ROLE.get(canonical_event, "tenant")
    allowed_fields = {
        f["name"]: f
        for f in trigger_available_fields(canonical_event, recipient_source=role)
    }

    if remote_schema is None:
        local_props = set(local_schema(canonical_event)["properties"].keys())
        filtered = {
            k: v
            for k, v in canonical_data.items()
            if k in local_props and (v is not None or k == "planned_vacate_date")
        }
        return filtered, validate_data(canonical_event, filtered)

    schema = checked_schema(remote_schema)
    remote_props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    additional_policy = schema.get("additionalProperties")
    strict_additional = additional_policy is False

    # Build canonical payload:
    # - When additionalProperties is false, strictly send only declared canonical fields.
    # - When additionalProperties is a subschema dict, keep local contract fields + declared fields.
    # - When additionalProperties is permitted (omitted or true), include all event-specific,
    #   role-authorized canonical business fields from the catalog.
    req_fields, cond_fields = EVENT_FIELDS[canonical_event]
    core_keys = set(req_fields) | set(cond_fields) | SCOPE_FIELDS | DISPLAY_FIELDS
    if strict_additional:
        target_keys = set(remote_props.keys())
    elif isinstance(additional_policy, dict):
        target_keys = core_keys | set(remote_props.keys())
    else:
        target_keys = set(allowed_fields.keys())

    payload: dict = {}
    for key in sorted(target_keys):
        if key not in allowed_fields or key not in canonical_data:
            continue
        val = canonical_data[key]
        if val is None:
            if key == "planned_vacate_date":
                prop_schema = remote_props.get(key)
                if not prop_schema or "null" in _schema_types(prop_schema):
                    payload[key] = None
            continue
        payload[key] = val

    errors = set(validate_mapped_data(payload, schema))

    # Also enforce local property format/type constraints on any emitted canonical field
    # so malformed source data never bypasses validation.
    local_props = local_schema(canonical_event).get("properties") or {}
    for field_name, val in payload.items():
        if field_name in local_props:
            prop_rule = local_props[field_name]
            v = validator_for({"type": "object", "properties": {field_name: prop_rule}})(
                {"type": "object", "properties": {field_name: prop_rule}}, format_checker=FORMATS,
            )
            for err in v.iter_errors({field_name: val}):
                errors.add(field_name)

    return payload, sorted(errors)


def analyze_discovered_events(
    events,
    *,
    legacy_events: dict[str, str] | None = None,
    existing_registry: list[dict] | None = None,
):
    """Deterministically resolve and validate central GET /events entries against local contracts."""
    existing_by_key = {
        (e.get("discovered_event"), e.get("canonical_event")): e
        for e in (existing_registry or [])
        if isinstance(e, dict)
    }

    # First pass: resolve each entry deterministically and detect canonical collisions (ambiguity)
    resolved_entries = []
    canonical_to_central: dict[str, list[str]] = {}
    for remote in events or []:
        if not isinstance(remote, dict):
            continue
        event_name = remote.get("event_name")
        canonical_event, resolution_method, resolution_error = resolve_canonical_event(remote)
        if canonical_event:
            canonical_to_central.setdefault(canonical_event, []).append(event_name)
        resolved_entries.append((remote, canonical_event, resolution_method, resolution_error))

    ambiguous_canonicals = {c for c, names in canonical_to_central.items() if len(names) > 1}

    registry: list[dict] = []
    compatible_by_local: dict[str, str] = {}
    unsupported_or_incompatible: list[dict] = []
    counts = {
        "discovered": 0,
        "compatible": 0,
        "incompatible": 0,
        "unsupported": 0,
        "ambiguous": 0,
        "workflow_unavailable": 0,
    }

    for remote, canonical_event, resolution_method, resolution_error in resolved_entries:
        counts["discovered"] += 1
        event_name = remote.get("event_name")
        description = remote.get("description") or ""
        pinned_version = remote.get("pinned_version")
        raw_schema = remote.get("input_schema") if isinstance(remote.get("input_schema"), dict) else {}
        wf_error = workflow_availability_error(remote)

        if canonical_event in ambiguous_canonicals:
            compat_status = "ambiguous"
            compatible = False
            available = remote.get("enabled") is not False and wf_error is None
            workflow_ready = wf_error is None
            incompatible_fields: list[str] = []
            errors = [
                f"Ambiguous central event resolution: multiple discovered events ({', '.join(canonical_to_central[canonical_event])}) resolve to '{canonical_event}'."
            ]
            s_hash = schema_fingerprint(raw_schema) if raw_schema else None
            counts["ambiguous"] += 1
        elif not canonical_event:
            compat_status = "unsupported"
            compatible = False
            available = remote.get("enabled") is not False and wf_error is None
            workflow_ready = wf_error is None
            incompatible_fields = []
            errors = [resolution_error] if resolution_error else ["Unsupported central event."]
            s_hash = schema_fingerprint(raw_schema) if raw_schema else None
            counts["unsupported"] += 1
        else:
            compat = check_canonical_event_compatibility(canonical_event, remote)
            compatible = compat["compatible"]
            compat_status = compat["status"]
            available = compat["available"]
            workflow_ready = compat["workflow_ready"]
            incompatible_fields = compat["incompatible_fields"]
            errors = compat["errors"]
            s_hash = compat["schema_hash"]
            if compatible:
                counts["compatible"] += 1
                compatible_by_local[canonical_event] = event_name
            elif compat_status == "workflow_unavailable":
                counts["workflow_unavailable"] += 1
                counts["incompatible"] += 1
            else:
                counts["incompatible"] += 1

        prev = existing_by_key.get((event_name, canonical_event))
        entry = {
            "discovered_event": event_name,
            "canonical_event": canonical_event,
            "resolution_method": "ambiguous" if canonical_event in ambiguous_canonicals else resolution_method,
            "description": description,
            "pinned_version": pinned_version,
            "version_resolution": "pinned" if pinned_version is not None else "current_published",
            "workflow_id": remote.get("workflow_id"),
            "workflow_name": remote.get("workflow_name"),
            "workflow_status": remote.get("workflow_status"),
            "workflow_ready": workflow_ready,
            "available": available,
            "compatible": compatible,
            "compatibility_status": compat_status,
            "incompatible_fields": incompatible_fields,
            "compatibility_errors": errors,
            "schema_hash": s_hash,
            "input_schema": raw_schema,
            "previous_verified_at": (prev or {}).get("verified_at") if compatible else None,
        }
        registry.append(entry)
        if not compatible:
            unsupported_or_incompatible.append(entry)

    return {
        "discovered_analysis": registry,
        "compatible_by_local_event": compatible_by_local,
        "unsupported_or_incompatible": unsupported_or_incompatible,
        "counts": counts,
        "categories": list(EVENT_CATEGORIES),
    }

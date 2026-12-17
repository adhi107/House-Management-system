"""Scoped, correlated, read-only business data for central HTTP workflow nodes."""
from datetime import timedelta
from hashlib import sha256
from hmac import compare_digest
import secrets
from typing import Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, model_validator

from app.api.dependencies.auth import require_super_admin
from app.database.connection import get_db
from app.models.enums import PaymentMethod
from app.services.whatsapp_delivery import normalize_phone, recipient_phone
from app.services.whatsapp_events import is_property_whatsapp_enabled, payment_under_review, utc
from app.services.whatsapp_payloads import scoped, fields
from app.utils.helpers import utcnow, serialize_doc

router = APIRouter(tags=["WhatsApp business lookups"])
ADMIN = "/super-admin/organizations/{org_id}/whatsapp"
bearer = HTTPBearer(auto_error=False)


class KeyLifetime(BaseModel):
    days: int = Field(default=30, ge=1, le=90)


async def organization(db, org_id):
    if not ObjectId.is_valid(org_id):
        raise HTTPException(404, "Organization not found")
    result = await db.organizations.find_one({"_id": ObjectId(org_id)})
    if not result:
        raise HTTPException(404, "Organization not found")
    return result


@router.post(ADMIN + "/lookup-key")
async def rotate_lookup_key(org_id: str, data: KeyLifetime, response: Response,
                            admin=Depends(require_super_admin), db=Depends(get_db)):
    await organization(db, org_id)
    token = f"{str(ObjectId(org_id))}.{secrets.token_urlsafe(32)}"
    expires = utcnow() + timedelta(days=data.days)
    result = await db.whatsapp_integrations.update_one({"_id": str(ObjectId(org_id))}, {"$set": {
        "lookup_key_hash": sha256(token.encode()).hexdigest(), "lookup_key_expires_at": expires,
        "lookup_key_updated_at": utcnow(), "lookup_key_updated_by": admin["id"],
    }})
    if not result.matched_count:
        raise HTTPException(409, "Configure the organization integration first")
    response.headers["Cache-Control"] = "no-store"
    return {"success": True, "key": token, "expires_at": expires}


@router.delete(ADMIN + "/lookup-key")
async def revoke_lookup_key(org_id: str, admin=Depends(require_super_admin), db=Depends(get_db)):
    await organization(db, org_id)
    await db.whatsapp_integrations.update_one({"_id": str(ObjectId(org_id))}, {
        "$unset": {"lookup_key_hash": "", "lookup_key_expires_at": ""},
        "$set": {"lookup_key_updated_at": utcnow(), "lookup_key_updated_by": admin["id"]},
    })
    return {"success": True}


class PaymentOption(BaseModel):
    method: PaymentMethod
    instructions: str = Field(min_length=1, max_length=1000)


class BusinessSettings(BaseModel):
    public_contact_source: Literal["none", "organization", "property_booking"] = "none"
    payment_options: list[PaymentOption] = Field(default_factory=list, max_length=10)
    payment_options_verified: bool = False
    verification_reference: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def verified_options(self):
        if self.payment_options and (not self.payment_options_verified or not (self.verification_reference or "").strip()):
            raise ValueError("Verify payment instructions and record their verification reference")
        return self


@router.get(ADMIN + "/business-settings")
async def read_business_settings(org_id: str, admin=Depends(require_super_admin), db=Depends(get_db)):
    await organization(db, org_id)
    mapping = await db.whatsapp_integrations.find_one({"_id": str(ObjectId(org_id))}) or {}
    return {"success": True, "data": mapping.get("business_settings", BusinessSettings().model_dump()),
            "lookup_key_configured": bool(mapping.get("lookup_key_hash")),
            "lookup_key_expires_at": mapping.get("lookup_key_expires_at")}


@router.put(ADMIN + "/business-settings")
async def save_business_settings(org_id: str, data: BusinessSettings, admin=Depends(require_super_admin), db=Depends(get_db)):
    await organization(db, org_id)
    settings = {**data.model_dump(mode="json"), "updated_at": utcnow(), "updated_by": admin["id"],
                "payment_options_verified_at": utcnow() if data.payment_options and data.payment_options_verified else None}
    result = await db.whatsapp_integrations.update_one({"_id": str(ObjectId(org_id))}, {"$set": {"business_settings": settings}})
    if not result.matched_count:
        raise HTTPException(409, "Configure the organization integration first")
    return {"success": True}


async def service_identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db=Depends(get_db)):
    token = credentials.credentials if credentials else ""
    org_id, _, secret = token.partition(".")
    if not ObjectId.is_valid(org_id) or not secret or len(token) > 256:
        raise HTTPException(401, "Invalid lookup credential")
    mapping = await db.whatsapp_integrations.find_one({"_id": org_id})
    digest = sha256(token.encode()).hexdigest()
    if (not mapping or not compare_digest(digest, mapping.get("lookup_key_hash", ""))
            or not mapping.get("lookup_key_expires_at") or utc(mapping["lookup_key_expires_at"]) <= utcnow()):
        raise HTTPException(401, "Invalid or expired lookup credential")
    return mapping


async def context(
    response: Response,
    request_id: str = Query(min_length=1, max_length=256),
    external_tenant_id: str = Query(min_length=1, max_length=100),
    recipient: str = Header(alias="X-WhatsApp-Recipient", min_length=1, max_length=30),
    mapping=Depends(service_identity), db=Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    if external_tenant_id != mapping.get("external_tenant_id"):
        raise HTTPException(403, "Tenant access denied")
    org = await organization(db, mapping["_id"])
    if org.get("status") not in (None, "active") or (org.get("settings") or {}).get("feature_whatsapp") is not True:
        raise HTTPException(403, "Organization lookups disabled")
    # Reject ambiguous correlation rather than picking another execution's recipient.
    rows = await db.whatsapp_outbox.find({
        "organization_id": mapping["_id"], "external_tenant_id": external_tenant_id,
        "request_id": request_id, "state": "accepted", "source": "rent_invoices",
    }).limit(2).to_list(2)
    if len(rows) != 1:
        raise HTTPException(404, "Original request not found")
    row = rows[0]
    invoice = await scoped(db, "rent_invoices", mapping["_id"], row["source_id"])
    if not invoice or row["role"] not in ("tenant", "owner"):
        raise HTTPException(404, "Business record not found")
    if row["role"] == "tenant" and invoice.get("tenant_id") != row["recipient_id"]:
        raise HTTPException(403, "Recipient access denied")
    if row["role"] == "owner" and row.get("event") != "rent.payment.review_required":
        raise HTTPException(403, "Recipient access denied")
    prop = await scoped(db, "properties", mapping["_id"], invoice.get("property_id"))
    unit = await scoped(db, "units", mapping["_id"], invoice.get("unit_id"))
    if (not prop or not is_property_whatsapp_enabled(org, prop) or not unit
            or unit.get("property_id") != invoice.get("property_id")
            or row.get("property_id") != invoice.get("property_id") or row.get("unit_id") != invoice.get("unit_id")):
        raise HTTPException(403, "Property access denied")
    phone = normalize_phone(recipient)
    current = await recipient_phone(db, row, invoice, org)
    if (not phone or current != phone or not row.get("recipient_hash")
            or not compare_digest(sha256(phone.encode()).hexdigest(), row["recipient_hash"])):
        raise HTTPException(403, "Recipient access denied")
    return mapping, row, org, invoice, prop, unit


@router.get("/whatsapp/business/invoices/{invoice_id}")
async def invoice_context(invoice_id: str, ctx=Depends(context), db=Depends(get_db)):
    mapping, row, org, invoice, prop, unit = ctx
    if invoice_id != str(invoice["_id"]):
        raise HTTPException(404, "Invoice not found")
    tenant = await scoped(db, "tenants", mapping["_id"], invoice.get("tenant_id"))
    if not tenant:
        raise HTTPException(404, "Resident not found")
    related = await db.rent_invoices.find({
        "organization_id": mapping["_id"], "tenant_id": invoice["tenant_id"],
        "status": {"$in": ["pending", "overdue", "partially_paid", "under_review"]},
    }, {"pending_amount": 1, "status": 1, "claimed_payment": 1, "payment_claimed": 1}).to_list(None)
    settings = mapping.get("business_settings") or {}
    contact_source = settings.get("public_contact_source", "none")
    contact = prop.get("booking_contact_phone") if contact_source == "property_booking" else (
        (org.get("contact_details") or {}).get("phone") if contact_source == "organization" else None
    )
    contact = normalize_phone(contact)
    options = settings.get("payment_options") or []
    verified = bool(options and settings.get("payment_options_verified") and settings.get("verification_reference"))
    result = {
        "invoice": {"invoice_id": invoice_id, **fields(invoice,
            "invoice_number", "billing_month", "due_date", "rent_amount", "maintenance_amount", "utility_amount",
            "other_charges", "discount", "total_amount", "paid_amount", "pending_amount", "status", "payment_claimed")},
        "property": {"property_id": str(prop["_id"]), "property_name": prop["name"],
                     "unit_id": str(unit["_id"]), "unit_label": f"{unit['room_number']} / {unit['bed_number']}"
                     if unit.get("room_number") and unit.get("bed_number") else unit.get("unit_number")},
        "balance": {"invoice_pending_amount": invoice.get("pending_amount"),
                    "resident_outstanding_amount": sum(r.get("pending_amount", 0) for r in related),
                    "resident_under_review_amount": sum(r.get("pending_amount", 0) for r in related if payment_under_review(r))},
        "administrator_contact": {"available": bool(contact), **({"phone": contact, "source": contact_source} if contact else {})},
        "payment_options": {"available": verified, "options": options if verified else []},
    }
    if row["role"] == "owner":
        result["claim"] = fields(invoice.get("claimed_payment") or {}, "status", "amount", "reported_at")
    return {"success": True, "as_of": utcnow(), "data": result}


@router.get("/whatsapp/business/payments/{payment_id}")
async def receipt_detail(payment_id: str, ctx=Depends(context), db=Depends(get_db)):
    mapping, row, org, invoice, prop, unit = ctx
    if row.get("event") != "rent.payment.confirmed" or row.get("context", {}).get("payment_id") != payment_id:
        raise HTTPException(404, "Payment not found")
    payment = await scoped(db, "payments", mapping["_id"], payment_id)
    if not payment or payment.get("invoice_id") != str(invoice["_id"]) or any(
        payment.get(key) != invoice.get(key) for key in ("tenant_id", "property_id", "unit_id")
    ):
        raise HTTPException(404, "Payment not found")
    return {"success": True, "as_of": utcnow(), "data": {
        "payment_id": payment_id, **fields(payment, "invoice_id", "receipt_number", "amount", "billing_month", "payment_date", "payment_method"),
    }}

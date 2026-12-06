"""Apply a rent payment once and finish its receipt and notification durably."""
from hashlib import sha256
import json
from math import isclose, isfinite

from bson import ObjectId
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from app.models.enums import NotificationType, PaymentMethod, RentStatus
from app.services.whatsapp_events import append_intents, intent
from app.utils.helpers import utcnow

PENDING_PAYMENTS = "pending_rent_payments"
PAYMENT_RESULT = "rent_payment_result"


def payment_operation_id(invoice, key):
    if key is None:
        return ObjectId()
    scope = json.dumps([invoice["organization_id"], str(invoice["_id"]), key]).encode()
    return ObjectId(sha256(scope).hexdigest()[:24])


async def finish_rent_payment(db, invoice, operation):
    payment = operation["payment"]
    key = {"_id": payment["_id"], "organization_id": invoice["organization_id"]}
    result = operation["result"]
    internal = {"fingerprint": operation["fingerprint"], "result": result}
    try:
        await db.payments.update_one(key, {"$setOnInsert": {**payment, PAYMENT_RESULT: internal}}, upsert=True)
    except DuplicateKeyError:
        if not await db.payments.find_one(key, {"_id": 1}):
            raise

    if payment.get("tenant_id"):
        if operation["verified"]:
            title = "Payment Verified & Receipt Generated"
            message = (
                f"Your payment of ₹{payment['amount']:,.0f} for {payment['billing_month']} rent has been "
                f"verified! Receipt #{payment['receipt_number']} is ready."
            )
        else:
            title = "Payment Confirmed"
            message = (
                f"Payment of ₹{payment['amount']:,.0f} received for {payment['billing_month']} rent "
                f"(Receipt #{payment['receipt_number']})."
            )
        try:
            await db.notifications.update_one(key, {"$setOnInsert": {
                **key, "tenant_id": payment["tenant_id"], "type": NotificationType.PAYMENT_RECEIVED,
                "title": title, "message": message, "read": False, "created_at": payment["created_at"],
            }}, upsert=True)
        except DuplicateKeyError:
            if not await db.notifications.find_one(key, {"_id": 1}):
                raise

    await db.rent_invoices.update_one({
        "_id": invoice["_id"], "organization_id": invoice["organization_id"],
        f"{PENDING_PAYMENTS}.payment._id": payment["_id"],
    }, {
        "$pull": {PENDING_PAYMENTS: {"payment._id": payment["_id"]}},
        **append_intents(intent(
            "rent.payment.confirmed", "confirmed", version=str(payment["_id"]),
            recipient_id=payment.get("tenant_id"), payment_id=str(payment["_id"]),
            pending_amount=result["pending_amount"], when=payment["created_at"],
        )),
    })
    return result


async def recover_rent_payments(db):
    async for invoice in db.rent_invoices.find({f"{PENDING_PAYMENTS}.0": {"$exists": True}}).limit(100):
        for operation in invoice[PENDING_PAYMENTS]:
            await finish_rent_payment(db, invoice, operation)


async def apply_rent_payment(db, invoice, owner_id, data, *, key=None, claim_id=None):
    operation_id = payment_operation_id(invoice, key)
    fingerprint = sha256(json.dumps(data.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
    invoice_key = {"_id": invoice["_id"], "organization_id": invoice["organization_id"]}
    verified = claim_id is not None
    for _ in range(5):
        for pending in invoice.get(PENDING_PAYMENTS, []):
            if pending["payment"]["_id"] == operation_id:
                if pending["fingerprint"] != fingerprint:
                    raise HTTPException(409, "The payment request was retried with different details")
                return await finish_rent_payment(db, invoice, pending)

        existing = await db.payments.find_one(
            {"_id": operation_id, "organization_id": invoice["organization_id"]}, {PAYMENT_RESULT: 1},
        )
        if existing:
            saved = existing[PAYMENT_RESULT]
            if saved["fingerprint"] != fingerprint:
                raise HTTPException(409, "The payment request was retried with different details")
            return saved["result"]

        claim = invoice.get("claimed_payment") or {}
        if verified:
            if (claim.get("reported_at") != claim_id or claim.get("status") != "pending_verification"
                    or invoice.get("status") != RentStatus.UNDER_REVIEW or invoice.get("payment_claimed") is False):
                raise HTTPException(409, "There is no matching payment claim awaiting verification")
            amount = data.verified_amount if data.verified_amount is not None else claim.get("amount")
            method = claim.get("payment_method") or PaymentMethod.UPI
            reference = claim.get("transaction_reference")
            payment_date = claim.get("payment_date")
            notes = data.notes or f"Verified tenant claim (Ref: {reference or 'N/A'})"
        else:
            amount, method, reference, payment_date, notes = (
                data.amount, data.payment_method, data.transaction_reference, data.payment_date, data.notes,
            )
        if not amount or not isfinite(amount) or amount <= 0:
            raise HTTPException(400, "Payment amount must be positive")
        if amount > invoice.get("pending_amount", 0) + 0.01 or invoice.get("pending_amount", 0) <= 0:
            raise HTTPException(400, f"Amount exceeds remaining balance of ₹{invoice.get('pending_amount', 0)}")

        new_paid = invoice.get("paid_amount", 0) + amount
        new_pending = max(0, invoice.get("total_amount", 0) - new_paid)
        if isclose(new_pending, 0, abs_tol=1e-9):
            new_pending = 0
        new_status = RentStatus.PAID if new_pending == 0 else RentStatus.PARTIALLY_PAID
        now = utcnow()
        sequence = await db.counters.find_one_and_update(
            {"_id": f"payment_{invoice['organization_id']}"}, {"$inc": {"seq": 1}}, upsert=True, return_document=True,
        )
        receipt = f"REC-{sequence.get('seq', 0):04d}"
        payment = {
            "_id": operation_id, **{key: invoice[key] for key in
                ("organization_id", "tenant_id", "unit_id", "property_id", "billing_month")},
            "invoice_id": str(invoice["_id"]), "receipt_number": receipt, "amount": amount,
            "payment_method": method, "transaction_reference": reference,
            "payment_date": payment_date or now.strftime("%Y-%m-%d"), "notes": notes,
            "recorded_by": owner_id, "created_at": now,
        }
        result = {
            "id": str(operation_id), "receipt_number": receipt, "status": new_status,
            "paid_amount": new_paid, "pending_amount": new_pending,
        }
        operation = {"payment": payment, "result": result, "fingerprint": fingerprint, "verified": verified}
        updates = {
            "paid_amount": new_paid, "pending_amount": new_pending, "status": new_status,
            "payment_claimed": False, "updated_at": now,
        }
        if verified:
            updates["claimed_payment"] = {
                **claim, "status": "approved", "verified_at": now.isoformat(), "receipt_number": receipt,
            }
        applied = await db.rent_invoices.update_one({
            **invoice_key, **{field: invoice.get(field) for field in
                              ("paid_amount", "pending_amount", "total_amount", "status", "payment_claimed", "claimed_payment")},
            f"{PENDING_PAYMENTS}.payment._id": {"$ne": operation_id},
        }, {"$set": updates, "$push": {PENDING_PAYMENTS: operation}})
        if applied.matched_count:
            return await finish_rent_payment(db, invoice, operation)
        invoice = await db.rent_invoices.find_one(invoice_key)
        if not invoice:
            raise HTTPException(404, "Invoice not found")
    raise HTTPException(409, "The invoice changed while recording the payment. Retry the request.")

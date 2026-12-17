"""Resolve business fields and check whether an event still describes live state."""
from datetime import timedelta

from bson import ObjectId

from app.services.booking_holds import active_hold
from app.services.unit_occupancy import INDIA_TIME
from app.services.whatsapp_events import reminder_eligible, utc


async def scoped(db, collection, org_id, identifier):
    if ObjectId.is_valid(identifier):
        return await db[collection].find_one({"_id": ObjectId(identifier), "organization_id": org_id})
    return None


def fields(record, *keys):
    return {key: record[key] for key in keys if record.get(key) is not None}


def hold_version(until):
    return utc(until).isoformat(timespec="milliseconds")


async def booking_ready(db, booking, now):
    org_id = booking["organization_id"]
    tenant_id = booking.get("onboarded_tenant_id")
    unit = await scoped(db, "units", org_id, booking.get("unit_id"))
    if not tenant_id or not unit or unit.get("status") not in (None, "vacant"):
        return False
    hold = active_hold(unit, utc(now))
    if not hold or hold["id"] != str(booking["_id"]) or unit.get("transfer_hold") or unit.get("room_transfer_release"):
        return False
    if any(unit.get(key, 0) != booking.get(key) for key in ("monthly_rent", "maintenance_charge", "security_deposit")):
        return False
    assignment = await db.tenant_assignments.find_one({
        "organization_id": org_id, "$or": [
            {"tenant_id": tenant_id, "is_active": True},
            {"tenant_id": tenant_id, "room_transfer.state": {"$in": ["preparing", "scheduled", "applying", "cancelling"]}},
            {"unit_id": str(unit["_id"]), "is_active": True},
        ],
    }, {"_id": 1})
    return assignment is None and bool(await scoped(db, "tenants", org_id, tenant_id))


async def rent_data(db, row, invoice, now):
    stage, context = row["stage"], row["context"]
    data = {"invoice_id": row["source_id"], **fields(invoice, "invoice_number", "billing_month", "due_date", "pending_amount")}
    if row["event"].startswith("rent.reminder."):
        if not reminder_eligible(invoice):
            return None
        competing = [{"event": {"$in": ["rent.reminder.upcoming", "rent.reminder.due_today", "rent.reminder.overdue",
                                         "rent.reminder.follow_up"]}, "stage": {"$ne": "owner_follow_up"}}]
        if stage != "owner_follow_up":
            competing = [
                {"event": "rent.reminder.follow_up", "stage": "owner_follow_up"},
                {"event": "rent.invoice.updated", "stage": "issued"},
            ]
        if await db.whatsapp_outbox.find_one({
            "organization_id": row["organization_id"], "source": "rent_invoices", "source_id": row["source_id"],
            "$or": competing,
            "state": "accepted", "accepted_at": {"$gte": now - timedelta(hours=12)},
        }, {"_id": 1}):
            return None
        return data
    if row["event"] == "rent.invoice.updated":
        if invoice.get("status") in ("waived", "under_review") or invoice.get("payment_claimed"):
            return None
        if stage == "issued" and not reminder_eligible(invoice):
            return None
        if stage == "issued" and await db.whatsapp_outbox.find_one({
            "organization_id": row["organization_id"], "source": "rent_invoices", "source_id": row["source_id"],
            "event": {"$in": ["rent.reminder.upcoming", "rent.reminder.due_today", "rent.reminder.overdue", "rent.reminder.follow_up"]},
            "state": {"$in": ["queued", "sending", "retry", "accepted"]},
            "when": {"$gte": now - timedelta(hours=12), "$lte": now + timedelta(hours=12)},
        }, {"_id": 1}):
            return None
        if stage == "revised":
            if context["due_date"] != invoice.get("due_date") or context["pending_amount"] != invoice.get("pending_amount"):
                return None
            if not await db.whatsapp_outbox.find_one({
                "organization_id": row["organization_id"], "source": "rent_invoices", "source_id": row["source_id"],
                "state": "accepted", "event": {"$in": [
                    "rent.invoice.updated", "rent.reminder.upcoming", "rent.reminder.due_today",
                    "rent.reminder.overdue", "rent.reminder.follow_up",
                ]},
            }, {"_id": 1}):
                return None
        return {**data, "change": stage}
    if row["event"] == "rent.payment.confirmed":
        payment = await scoped(db, "payments", row["organization_id"], context["payment_id"])
        if not payment or payment.get("invoice_id") != row["source_id"] or any(
            payment.get(key) != invoice.get(key) for key in ("tenant_id", "property_id", "unit_id")
        ):
            return None
        return {
            "invoice_id": row["source_id"], "payment_id": str(payment["_id"]),
            **fields(payment, "billing_month", "amount", "receipt_number"),
            "pending_amount": context["pending_amount"],
        }

    claim = invoice.get("claimed_payment") or {}
    if claim.get("reported_at") != context.get("reported_at"):
        return None
    if stage == "reported" and claim.get("status") == "pending_verification" and invoice.get("status") == "under_review":
        resident = await scoped(db, "tenants", row["organization_id"], invoice.get("tenant_id"))
        if resident:
            return {**data, "resident_name": resident["full_name"], **fields(claim, "amount", "reported_at")}
    if stage == "rejected" and claim.get("status") == "rejected" and claim.get("rejected_at") == context.get("rejected_at"):
        return {**data, "reason": claim["rejection_reason"], **fields(claim, "reported_at", "rejected_at")}
    return None


async def booking_data(db, row, booking, now):
    stage = row["stage"]
    until = booking["hold_until"]
    active = utc(until) > now
    status = booking["status"]
    if stage == "expired":
        valid = not active and status in ("pending", "confirmed") and hold_version(until) == row["version"]
    elif stage == "ready_to_assign":
        valid = active and status == "confirmed" and await booking_ready(db, booking, now)
    else:
        valid = status == stage and (active or stage == "released")
    if not valid:
        return None
    return {
        "booking_id": row["source_id"], "status": stage, "hold_until": hold_version(until),
        **fields(booking, "move_in_date", "onboarded_tenant_id"),
        **({"applicant_name": booking["full_name"]} if row["role"] == "owner" else {}),
    }


async def occupancy_data(db, row, assignment):
    stage, context = row["stage"], row["context"]
    data = {"assignment_id": row["source_id"], "change": stage}
    if stage.startswith("transfer_"):
        transfer = assignment.get("room_transfer") or {}
        state = stage.removeprefix("transfer_")
        if transfer.get("id") != row["version"] or transfer.get("state") != state:
            return None
        if stage == "transfer_cancelled" and not await db.whatsapp_outbox.find_one({
            "organization_id": row["organization_id"], "source_id": row["source_id"],
            "event": row["event"], "stage": "transfer_scheduled", "version": row["version"], "state": "accepted",
        }, {"_id": 1}):
            return None
        return {
            **data, "transfer_id": transfer["id"], "effective_date": transfer["effective_date"],
            "source_property_id": assignment["property_id"], "source_unit_id": assignment["unit_id"],
        }
    if stage == "vacated" and not assignment.get("is_active") and assignment.get("vacated_date") == context["vacated_date"]:
        return {**data, "vacated_date": assignment["vacated_date"]}
    if not assignment.get("is_active"):
        return None
    if stage == "assigned":
        return {**data, "joining_date": assignment["joining_date"], **fields(context, "booking_id")}
    if stage.startswith("move_out_") and assignment.get("planned_vacate_date") == context["planned_vacate_date"]:
        return {**data, "planned_vacate_date": context["planned_vacate_date"]}
    return None


async def business_data(db, row, source, now):
    org_id, stage, context = row["organization_id"], row["stage"], row["context"]
    if row["source"] == "rent_invoices":
        return await rent_data(db, row, source, now)
    if row["source"] == "room_bookings":
        return await booking_data(db, row, source, now)
    if row["event"] == "portal.access_ready":
        resident = await scoped(db, "tenants", org_id, row["recipient_id"])
        account = await scoped(db, "users", org_id, (resident or {}).get("user_id"))
        if (not resident or not resident.get("has_portal_access") or not account
                or account.get("is_active") is False or account.get("role") != "tenant"
                or str(account["_id"]) != row["version"] or not account.get("email")):
            return None
        if row["source"] == "tenant_assignments" and not source.get("is_active"):
            return None
        data = {"tenant_id": row["recipient_id"], "login_id": account["email"]}
        if row["source"] == "tenant_assignments":
            data.update(assignment_id=row["source_id"], joining_date=source["joining_date"])
        return data
    if row["source"] == "tenant_assignments":
        return await occupancy_data(db, row, source)
    if row["source"] == "maintenance_requests":
        if not source.get("tenant_id"):
            return None
        if stage == "opened" and source["status"] != "open":
            return None
        if stage == "status_changed" and source["status"] != context["status"]:
            return None
        if stage == "status_changed" and source["status"] == "closed" and await db.whatsapp_outbox.find_one({
            "organization_id": org_id, "source_id": row["source_id"], "event": row["event"],
            "context.status": "resolved", "state": "accepted",
        }, {"_id": 1}):
            return None
        return {"request_id": row["source_id"], **fields(source, "request_number", "priority", "category", "status")}
    if row["source"] == "rental_agreements":
        if source.get("status") not in ("active", "expiring"):
            return None
        if stage == "ending_soon":
            today = now.astimezone(INDIA_TIME).date()
            end = source["end_date"]
            if end != context["end_date"] or not today.isoformat() <= end <= (today + timedelta(days=30)).isoformat():
                return None
            successor = await db.rental_agreements.find_one({
                "organization_id": org_id, "_id": {"$ne": source["_id"]},
                "tenant_id": source["tenant_id"], "unit_id": source["unit_id"],
                "start_date": {"$lte": end}, "end_date": {"$gt": end}, "status": "active",
            }, {"_id": 1})
            if successor:
                return None
        return {"agreement_id": row["source_id"], "change": stage, **fields(source, "agreement_number", "start_date", "end_date", "status")}
    if row["source"] == "announcements" and source.get("send_whatsapp"):
        if stage == "tenant" and source.get("tenant_id") != row["recipient_id"]:
            return None
        if stage == "building" and source.get("property_id") != row.get("property_id"):
            return None
        return {"announcement_id": row["source_id"], **fields(source, "title", "message", "target")}
    return None


def _put(target: dict, key: str, value, *, overwrite: bool = True) -> None:
    if not overwrite and key in target:
        return
    if value is None:
        return
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return
    target[key] = value


def _unit_display_label(unit: dict | None) -> str | None:
    if not unit:
        return None
    if unit.get("room_number") and unit.get("bed_number") is not None:
        return f"{unit['room_number']} / {unit['bed_number']}"
    return unit.get("unit_number")


async def build_canonical_business_data(db, row, org, legacy_data: dict) -> dict:
    """Resolve canonical business field values strictly from authorized MongoDB documents."""
    from app.services.whatsapp_contracts import PROPERTY_TYPE_LABELS

    org_id = row["organization_id"]
    role = row.get("role")
    catalog_data = dict(legacy_data)

    # Organization fields
    _put(catalog_data, "organization_code", (org or {}).get("organization_code"))
    org_contact = (org or {}).get("contact_details") or {}
    _put(catalog_data, "organization_phone", org_contact.get("phone"))
    _put(catalog_data, "organization_email", org_contact.get("email"))
    _put(catalog_data, "organization_city", org_contact.get("city"))

    source = await scoped(db, row["source"], org_id, row["source_id"]) or {}

    # Owner details
    owner_id = source.get("owner_id") if row["source"] == "room_bookings" else (org or {}).get("owner_user_id")
    if owner_id and ObjectId.is_valid(owner_id):
        organizations = [org_id, None] if owner_id == (org or {}).get("owner_user_id") else [org_id]
        owner_doc = await db.users.find_one({
            "_id": ObjectId(owner_id), "role": "owner", "organization_id": {"$in": organizations},
        })
        if owner_doc:
            _put(catalog_data, "owner_id", str(owner_doc["_id"]))
            _put(catalog_data, "owner_name", owner_doc.get("full_name"))
            if role == "owner":
                _put(catalog_data, "owner_phone", owner_doc.get("phone"))
                _put(catalog_data, "owner_email", owner_doc.get("email"))

    # Property & Unit details
    prop_id = legacy_data.get("property_id")
    unit_id = legacy_data.get("unit_id")
    if prop_id:
        prop = await scoped(db, "properties", org_id, prop_id)
        if prop:
            _put(catalog_data, "property_name", prop.get("name"))
            ptype = prop.get("property_type")
            _put(catalog_data, "property_type", ptype)
            _put(catalog_data, "property_type_label", PROPERTY_TYPE_LABELS.get(ptype) if ptype else None)
            _put(catalog_data, "property_city", prop.get("city"))
            _put(catalog_data, "property_state", prop.get("state"))
            _put(catalog_data, "property_address", prop.get("address"))
            _put(catalog_data, "booking_contact_phone", prop.get("booking_contact_phone"))
    if unit_id:
        unit = await scoped(db, "units", org_id, unit_id)
        if unit:
            _put(catalog_data, "unit_label", _unit_display_label(unit))
            _put(catalog_data, "unit_number", unit.get("unit_number"))
            _put(catalog_data, "room_number", unit.get("room_number"))
            if unit.get("bed_number") is not None:
                _put(catalog_data, "bed_number", str(unit["bed_number"]))
            _put(catalog_data, "floor_number", unit.get("floor_number"))
            _put(catalog_data, "unit_type", unit.get("unit_type"))
            _put(catalog_data, "unit_monthly_rent", unit.get("monthly_rent"))
            _put(catalog_data, "unit_maintenance_charge", unit.get("maintenance_charge"))
            _put(catalog_data, "unit_security_deposit", unit.get("security_deposit"))

    # Tenant details
    tenant_id = None
    if row["source"] == "tenants":
        tenant_id = row["source_id"]
    elif row["source"] == "announcements":
        tenant_id = row.get("recipient_id")
    elif row["source"] == "room_bookings":
        tenant_id = source.get("onboarded_tenant_id")
    else:
        tenant_id = source.get("tenant_id")
    if tenant_id:
        _put(catalog_data, "tenant_id", tenant_id)
        tenant_doc = await scoped(db, "tenants", org_id, tenant_id)
        if tenant_doc:
            _put(catalog_data, "tenant_name", tenant_doc.get("full_name"))
            _put(catalog_data, "customer_name", tenant_doc.get("full_name"))
            _put(catalog_data, "tenant_occupation", tenant_doc.get("occupation"))
            if role in ("tenant", "owner"):
                _put(catalog_data, "tenant_phone", tenant_doc.get("phone"))
                _put(catalog_data, "tenant_email", tenant_doc.get("email"))

    # Collection-specific enrichment
    if row["source"] == "rent_invoices":
        preserve_snapshot = row["event"] == "rent.payment.confirmed"
        for key in ("invoice_number", "due_date", "rent_amount", "maintenance_amount",
                    "utility_amount", "other_charges", "discount", "total_amount", "paid_amount", "pending_amount"):
            _put(catalog_data, key, source.get(key), overwrite=not (preserve_snapshot and key in catalog_data))
        _put(catalog_data, "invoice_status", source.get("status"))
        _put(catalog_data, "invoice_notes", source.get("notes"))
        _put(catalog_data, "outstanding_amount", catalog_data.get("pending_amount"), overwrite=False)
        if row["event"].startswith("rent.reminder.") or row["event"] == "rent.invoice.updated":
            # Rent reminders/invoices have no payment transaction; expose outstanding due amount
            # for central templates expecting `amount`, while payment events keep `amount` strictly
            # as the actual/claimed payment amount.
            _put(catalog_data, "amount", catalog_data.get("pending_amount"), overwrite=False)
        if tenant_id:
            open_invoices = await db.rent_invoices.find({
                "organization_id": org_id, "tenant_id": tenant_id,
                "status": {"$in": ["pending", "overdue", "partially_paid", "under_review"]},
            }, {"pending_amount": 1}).to_list(None)
            catalog_data["resident_outstanding_amount"] = sum(inv.get("pending_amount", 0) for inv in open_invoices)
        if row["event"] == "rent.payment.confirmed":
            pay_id = (row.get("context") or {}).get("payment_id")
            payment = await scoped(db, "payments", org_id, pay_id) if pay_id else None
            if payment:
                _put(catalog_data, "payment_method", payment.get("payment_method"))
                _put(catalog_data, "payment_date", payment.get("payment_date"))
                _put(catalog_data, "transaction_reference", payment.get("transaction_reference"))
                _put(catalog_data, "payment_notes", payment.get("notes"))
        elif row["event"] in ("rent.payment.review_required", "rent.payment.not_verified"):
            claim = source.get("claimed_payment") or {}
            _put(catalog_data, "amount", claim.get("amount"))
            _put(catalog_data, "payment_method", claim.get("payment_method"))
            _put(catalog_data, "payment_date", claim.get("payment_date"))
            _put(catalog_data, "transaction_reference", claim.get("transaction_reference"))

    elif row["source"] == "room_bookings":
        _put(catalog_data, "applicant_name", source.get("full_name"))
        _put(catalog_data, "customer_name", source.get("full_name"), overwrite=False)
        if role in ("owner", "applicant"):
            _put(catalog_data, "applicant_phone", source.get("phone"))
            _put(catalog_data, "applicant_email", source.get("email"))
        for key in ("monthly_rent", "maintenance_charge", "security_deposit"):
            _put(catalog_data, key, source.get(key))

    elif row["source"] == "tenant_assignments":
        for key in ("monthly_rent", "maintenance_charge", "security_deposit", "rent_due_day"):
            _put(catalog_data, key, source.get(key))
        booking_id = legacy_data.get("booking_id")
        if booking_id:
            booking = await scoped(db, "room_bookings", org_id, booking_id)
            if booking:
                _put(catalog_data, "applicant_name", booking.get("full_name"))
        src_prop_id = legacy_data.get("source_property_id")
        src_unit_id = legacy_data.get("source_unit_id")
        if src_prop_id:
            src_prop = await scoped(db, "properties", org_id, src_prop_id)
            _put(catalog_data, "source_property_name", (src_prop or {}).get("name"))
        if src_unit_id:
            src_unit = await scoped(db, "units", org_id, src_unit_id)
            _put(catalog_data, "source_unit_label", _unit_display_label(src_unit))

    elif row["source"] == "tenants" and row["event"] == "portal.access_ready":
        assignment_id = legacy_data.get("assignment_id")
        if assignment_id:
            assignment = await scoped(db, "tenant_assignments", org_id, assignment_id)
            if assignment:
                for key in ("monthly_rent", "maintenance_charge", "security_deposit", "rent_due_day"):
                    _put(catalog_data, key, assignment.get(key))
        booking_id = (row.get("context") or {}).get("booking_id")
        if booking_id:
            _put(catalog_data, "booking_id", booking_id)
            booking = await scoped(db, "room_bookings", org_id, booking_id)
            if booking:
                _put(catalog_data, "applicant_name", booking.get("full_name"))

    elif row["source"] == "maintenance_requests":
        _put(catalog_data, "maintenance_title", source.get("title"))
        _put(catalog_data, "maintenance_description", source.get("description"))
        _put(catalog_data, "maintenance_notes", source.get("notes"))
        _put(catalog_data, "assigned_to", source.get("assigned_to"))

    elif row["source"] == "rental_agreements":
        _put(catalog_data, "monthly_rent", source.get("monthly_rent"))
        _put(catalog_data, "security_deposit", source.get("security_deposit"))

    return catalog_data


build_rule_business_data = build_canonical_business_data

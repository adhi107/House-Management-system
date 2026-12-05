from datetime import timezone


def booking_time(now):
    # Motor returns BSON timestamps as naive UTC by default.
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def active_hold(unit, now):
    hold = unit.get("booking_hold") or {}
    expires = hold.get("expires_at")
    return hold if expires and booking_time(expires) > now else None


def unheld_filter(now):
    return {"transfer_hold": None, "room_transfer_release": None, "$or": [
        {"booking_hold.expires_at": {"$exists": False}},
        {"booking_hold.expires_at": {"$lte": now}},
    ]}

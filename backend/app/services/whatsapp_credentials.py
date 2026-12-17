"""Store tenant credentials as ciphertext and synchronize tenant-scoped WhatsApp registries."""
from datetime import timedelta
import logging
import os
import re
from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from secrets import token_bytes
from uuid import uuid4

from bson import ObjectId
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
import httpx
from pymongo.errors import DuplicateKeyError

from app.config.settings import settings
from app.services import whatsapp_client as wa_client
from app.services.whatsapp_client import PlatformError, WhatsAppClient, platform_http
from app.services.whatsapp_contracts import analyze_discovered_events
from app.services.whatsapp_events import EVENT_FIELDS, incompatible_mapping, utc
from app.utils.helpers import utcnow

logger = logging.getLogger(__name__)

INTEGRATION_STATUS_LABELS = {
    "disabled": "Disabled",
    "connecting": "Connecting",
    "connected": "Connected",
    "synchronizing": "Synchronizing",
    "ready": "Ready",
    "partially_ready": "Partially Ready",
    "incompatible_contract": "Incompatible Contract",
    "authentication_failed": "Authentication Failed",
    "central_platform_unavailable": "Central Platform Unavailable",
}


def credential_configured(mapping):
    return bool(mapping and (mapping.get("encrypted_api_key") or mapping.get("credential_ref")))


def _cipher():
    master_key = settings.WHATSAPP_MASTER_KEY
    if master_key:
        try:
            key = b64decode(master_key.get_secret_value(), altchars=b"-_", validate=True)
            if len(key) == 32:
                return AESGCM(key)
        except (ValueError, Base64Error):
            pass
    raise HTTPException(503, "WhatsApp credential storage is not configured")


def _scope(organization_id, external_tenant_id):
    return f"housingapp:whatsapp:v1:{organization_id}:{external_tenant_id}".encode()


def _encrypt(api_key, organization_id, external_tenant_id):
    nonce = token_bytes(12)
    protected = _cipher().encrypt(nonce, api_key.encode(), _scope(organization_id, external_tenant_id))
    return urlsafe_b64encode(nonce + protected).decode("ascii")


def resolve_credential(mapping):
    if not mapping:
        return None
    if encrypted := mapping.get("encrypted_api_key"):
        try:
            payload = b64decode(encrypted, altchars=b"-_", validate=True)
            return _cipher().decrypt(
                payload[:12], payload[12:], _scope(mapping["_id"], mapping["external_tenant_id"]),
            ).decode()
        except (HTTPException, InvalidTag, ValueError, Base64Error, KeyError, TypeError):
            return None
    reference = mapping.get("credential_ref")
    if isinstance(reference, str) and re.fullmatch(r"WHATSAPP_CREDENTIAL_[A-Z0-9_]+", reference):
        return os.environ.get(reference)
    return None


async def validate_credential(external_tenant_id, api_key):
    try:
        async with platform_http() as http:
            health = await WhatsAppClient(http).health({"external_tenant_id": external_tenant_id}, api_key)
    except PlatformError as error:
        if error.status_code == 401:
            raise HTTPException(422, "The central platform rejected the WhatsApp API key") from None
        if error.status_code in (403, 404):
            raise HTTPException(422, "The WhatsApp API key cannot access this Client Code") from None
        raise HTTPException(502, "The central WhatsApp status API could not validate the key") from None
    except httpx.TransportError:
        raise HTTPException(502, "The central WhatsApp status API could not validate the key") from None
    if health.get("external_tenant_id") != external_tenant_id:
        raise HTTPException(422, "The WhatsApp API key returned a different Client Code")
    if not (health.get("available") and health.get("whatsapp_enabled") and health.get("whatsapp_configured")):
        raise HTTPException(422, "WhatsApp is unavailable or unconfigured for this Client Code")


async def prepare_credential(organization_id, client_code, supplied_key, existing=None, *, external_tenant_id=None):
    assigned_id = external_tenant_id or (existing or {}).get("external_tenant_id") or client_code
    if assigned_id != assigned_id.strip() or not assigned_id.isprintable():
        raise HTTPException(422, "Enter the assigned external tenant ID without surrounding whitespace")
    if supplied_key is None:
        if existing and assigned_id != existing.get("external_tenant_id"):
            raise HTTPException(422, "Re-enter the integration key when changing the assigned external tenant ID")
        api_key = resolve_credential(existing)
        if not api_key:
            raise HTTPException(422, "Enter a WhatsApp API key to enable WhatsApp Alerts")
        # Existing environment-backed mappings keep their previously assigned external ID.
        await validate_credential(existing["external_tenant_id"], api_key)
        return None

    api_key = supplied_key.get_secret_value().strip()
    if not api_key or not api_key.isascii() or any(character.isspace() or not character.isprintable() for character in api_key):
        raise HTTPException(422, "Enter a valid WhatsApp API key")
    encrypted = _encrypt(api_key, organization_id, assigned_id)
    await validate_credential(assigned_id, api_key)
    return {
        "external_tenant_id": assigned_id,
        "encrypted_api_key": encrypted,
        "credential_version": uuid4().hex,
        "credential_validated_at": utcnow(),
        "verified": False,
        "integration_status": "connecting",
        "status_label": INTEGRATION_STATUS_LABELS["connecting"],
        "sync_needed": True,
        "updated_at": utcnow(),
    }


async def save_credential(db, organization_id, prepared, existing=None):
    try:
        if not existing:
            await db.whatsapp_integrations.insert_one({"_id": organization_id, "events": {}, **prepared})
            return
        changes = await db.whatsapp_integrations.update_one(
            {"_id": organization_id, "credential_version": existing.get("credential_version"),
             "updated_at": existing.get("updated_at")},
            {"$set": prepared, "$unset": {
                "credential_ref": "", "verified_at": "",
                "sync_lease_token": "", "sync_lease_until": "",
            }},
        )
    except DuplicateKeyError:
        raise HTTPException(409, "This Client Code already has a WhatsApp integration") from None
    if not changes.matched_count:
        raise HTTPException(409, "The WhatsApp integration changed while you were editing. Refresh and retry.")


def seal_payload(envelope, secret, identity):
    """Protect durable replay data with the scoped outbound credential, not plaintext."""
    import json
    from hashlib import sha256
    key = sha256(b"housingapp:outbox:v1:" + secret.encode()).digest()
    nonce = token_bytes(12)
    raw = json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return urlsafe_b64encode(nonce + AESGCM(key).encrypt(nonce, raw, identity.encode())).decode()


def open_payload(ciphertext, secret, identity):
    import json
    from hashlib import sha256
    key = sha256(b"housingapp:outbox:v1:" + secret.encode()).digest()
    raw = b64decode(ciphertext, altchars=b"-_", validate=True)
    return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], identity.encode()))


def integration_readiness_summary(
    org: dict | None,
    mapping: dict | None,
    *,
    global_delivery_enabled: bool | None = None,
) -> dict:
    """Compute non-secret integration readiness and live-delivery readiness for an organization."""
    org_settings = (org or {}).get("settings") or {}
    org_enabled = org_settings.get("feature_whatsapp") is True
    org_active = bool(org) and org.get("status") in (None, "active")
    live_flag = settings.WHATSAPP_DELIVERY_ENABLED if global_delivery_enabled is None else bool(global_delivery_enabled)
    key_configured = credential_configured(mapping)
    has_registry = isinstance((mapping or {}).get("event_registry"), list)

    if not org_enabled:
        status_code = "disabled"
        conn_status = "disabled"
        reason = "Organization WhatsApp Alerts are disabled."
    elif not mapping or not key_configured:
        status_code = "authentication_failed" if mapping else "disabled"
        conn_status = "unconfigured"
        reason = "Configure External Tenant ID and WhatsApp API key to connect."
    else:
        raw_status = mapping.get("integration_status")
        if raw_status in INTEGRATION_STATUS_LABELS:
            status_code = raw_status
        elif mapping.get("verified") is True and (mapping.get("events") or has_registry):
            status_code = "ready"
        else:
            status_code = "connecting"
        conn_status = mapping.get("connection_status") or (
            "connected" if status_code in ("ready", "partially_ready", "connected", "incompatible_contract")
            else "authentication_failed" if status_code == "authentication_failed"
            else "unavailable" if status_code == "central_platform_unavailable"
            else "connecting"
        )
        reason = mapping.get("status_reason") or ""

    registry = (mapping or {}).get("event_registry") if has_registry else []
    discovered_count = (mapping or {}).get("discovered_count")
    if discovered_count is None:
        discovered_count = len(registry) if has_registry else len((mapping or {}).get("events") or {})
    compatible_count = (mapping or {}).get("compatible_count")
    if compatible_count is None:
        compatible_count = (
            sum(1 for e in registry if e.get("compatible"))
            if has_registry
            else (len((mapping or {}).get("events") or {}) if (mapping or {}).get("verified") else 0)
        )
    incompatible_count = (mapping or {}).get("incompatible_count")
    if incompatible_count is None:
        incompatible_count = max(0, discovered_count - compatible_count)

    integration_ready = status_code in ("ready", "partially_ready")
    live_delivery_ready = bool(live_flag and org_enabled and org_active and integration_ready)

    return {
        "integration_status": status_code,
        "status_label": INTEGRATION_STATUS_LABELS.get(status_code, status_code),
        "status_reason": reason,
        "connection_status": conn_status,
        "key_configured": key_configured,
        "external_tenant_id": (mapping or {}).get("external_tenant_id"),
        "discovered_count": discovered_count,
        "compatible_count": compatible_count,
        "incompatible_count": incompatible_count,
        "unsupported_count": (mapping or {}).get("unsupported_count", 0),
        "last_synced_at": (mapping or {}).get("last_synced_at"),
        "sync_expires_at": (mapping or {}).get("sync_expires_at"),
        "sync_error": (mapping or {}).get("sync_error"),
        "verified": integration_ready or bool((mapping or {}).get("verified") is True),
        "verified_at": (mapping or {}).get("verified_at"),
        "integration_ready": integration_ready,
        "global_delivery_enabled": live_flag,
        "live_delivery_ready": live_delivery_ready,
        "migration_status": (mapping or {}).get("migration_status"),
        "migration_warnings": (mapping or {}).get("migration_warnings") or [],
    }


def _build_sync_outcome(
    *,
    org_id: str,
    mapping: dict,
    events_payload: dict,
    now,
    sync_interval_seconds: int,
) -> dict:
    existing_registry = mapping.get("event_registry") if isinstance(mapping.get("event_registry"), list) else []
    legacy_events = mapping.get("legacy_events")
    if legacy_events is None and isinstance(mapping.get("events"), dict) and mapping.get("events"):
        legacy_events = dict(mapping["events"])

    raw_events = events_payload.get("events", [])
    analyzed = analyze_discovered_events(
        raw_events,
        legacy_events=legacy_events,
        existing_registry=existing_registry,
    )
    counts = analyzed["counts"]
    compatible_map = dict(analyzed["compatible_by_local_event"])
    contracts_map: dict[str, dict] = {}
    default_verified_at = mapping.get("credential_validated_at") or mapping.get("verified_at") or now

    final_registry: list[dict] = []
    for entry in analyzed["discovered_analysis"]:
        ev_verified_at = None
        if entry["compatible"]:
            ev_verified_at = entry.get("previous_verified_at") or default_verified_at
            contracts_map[entry["canonical_event"]] = entry["input_schema"]
        item = {
            "organization_id": org_id,
            "external_tenant_id": mapping["external_tenant_id"],
            "discovered_event": entry["discovered_event"],
            "canonical_event": entry["canonical_event"],
            "resolution_method": entry["resolution_method"],
            "description": entry["description"],
            "pinned_version": entry["pinned_version"],
            "version_resolution": entry["version_resolution"],
            "workflow_id": entry["workflow_id"],
            "workflow_name": entry["workflow_name"],
            "workflow_status": entry["workflow_status"],
            "workflow_ready": entry["workflow_ready"],
            "available": entry["available"],
            "compatible": entry["compatible"],
            "compatibility_status": entry["compatibility_status"],
            "incompatible_fields": entry["incompatible_fields"],
            "compatibility_errors": entry["compatibility_errors"],
            "schema_hash": entry["schema_hash"],
            "input_schema": entry["input_schema"],
            "last_synced_at": now,
            "verified_at": ev_verified_at,
            "sync_error": None,
        }
        final_registry.append(item)

    # Backward-compatible migration handling for legacy non-canonical manual mappings:
    # do not silently break existing working integrations if central GET /events lacks a canonical ID.
    migration_status = mapping.get("migration_status")
    migration_warnings: list[str] = []
    if legacy_events:
        raw_by_name = {
            e.get("event_name"): e
            for e in raw_events
            if isinstance(e, dict) and e.get("event_name")
        }
        unresolved_legacy = False
        for local_ev, central_ev in legacy_events.items():
            if local_ev not in EVENT_FIELDS or not central_ev:
                continue
            if local_ev in compatible_map:
                continue
            remote_entry = raw_by_name.get(central_ev)
            if not remote_entry:
                continue
            from app.services.whatsapp_contracts import workflow_availability_error
            if not workflow_availability_error(remote_entry) and not incompatible_mapping(
                local_ev, remote_entry.get("input_schema") or {},
            ):
                unresolved_legacy = True
                migration_warnings.append(
                    f"Legacy mapping '{local_ev}' -> '{central_ev}' requires central canonical identifier metadata (source_event/canonical_event) for automatic migration; preserved in compatibility mode."
                )
                compatible_map[local_ev] = central_ev
                contracts_map[local_ev] = remote_entry.get("input_schema") or {}
        if unresolved_legacy:
            migration_status = "manual_review_required"
        elif counts["discovered"] > 0:
            migration_status = "migrated"

    discovered_count = counts["discovered"]
    compatible_count = counts["compatible"]
    incompatible_count = discovered_count - compatible_count

    if discovered_count == 0:
        status_code = "connected"
        verified = False
        status_reason = "Connected to central platform, but no WhatsApp events are enabled for this tenant yet."
    elif compatible_count == discovered_count and compatible_count > 0:
        status_code = "ready"
        verified = True
        status_reason = f"All {compatible_count} discovered central events are compatible and ready."
    elif compatible_count > 0:
        status_code = "partially_ready"
        verified = True
        status_reason = f"{compatible_count} of {discovered_count} discovered events are compatible; {incompatible_count} require attention."
    else:
        status_code = "incompatible_contract"
        verified = False
        status_reason = f"None of the {discovered_count} discovered central events are compatible with HousingApp contracts."

    integration_verified_at = mapping.get("verified_at") if (verified and mapping.get("verified_at")) else (
        default_verified_at if verified else None
    )

    patch = {
        "integration_status": status_code,
        "status_label": INTEGRATION_STATUS_LABELS[status_code],
        "status_reason": status_reason,
        "connection_status": "connected",
        "event_registry": final_registry,
        "events": compatible_map,
        "contracts": contracts_map,
        "discovered_count": discovered_count,
        "compatible_count": compatible_count,
        "incompatible_count": incompatible_count,
        "unsupported_count": counts["unsupported"],
        "last_synced_at": now,
        "sync_expires_at": now + timedelta(seconds=sync_interval_seconds),
        "sync_error": None,
        "sync_needed": False,
        "verified": verified,
        "updated_at": now,
    }
    if integration_verified_at is not None:
        patch["verified_at"] = integration_verified_at
    if legacy_events is not None and mapping.get("legacy_events") is None:
        patch["legacy_events"] = legacy_events
    if migration_status is not None:
        patch["migration_status"] = migration_status
    patch["migration_warnings"] = migration_warnings
    return patch


async def sync_organization_events(
    db,
    organization_id: str,
    *,
    client: WhatsAppClient | None = None,
    force: bool = False,
    now=None,
    sync_interval_seconds: int | None = None,
) -> dict:
    """Discover and synchronize central WhatsApp events and readiness for a single organization."""
    now = now or utcnow()
    interval = sync_interval_seconds or settings.WHATSAPP_SYNC_INTERVAL_SECONDS
    org = await db.organizations.find_one({"_id": ObjectId(organization_id)}) if ObjectId.is_valid(organization_id) else None
    mapping = await db.whatsapp_integrations.find_one({"_id": organization_id})

    if not org:
        return integration_readiness_summary(None, mapping)

    org_enabled = (org.get("settings") or {}).get("feature_whatsapp") is True
    if not org_enabled:
        if mapping:
            await db.whatsapp_integrations.update_one(
                {"_id": organization_id},
                {"$set": {
                    "integration_status": "disabled",
                    "status_label": INTEGRATION_STATUS_LABELS["disabled"],
                    "status_reason": "Organization WhatsApp Alerts are disabled.",
                    "connection_status": "disabled",
                    "updated_at": now,
                }, "$unset": {"sync_lease_token": "", "sync_lease_until": ""}},
            )
            mapping = await db.whatsapp_integrations.find_one({"_id": organization_id})
        return integration_readiness_summary(org, mapping)

    secret = resolve_credential(mapping)
    if not mapping or not secret or not mapping.get("external_tenant_id"):
        if mapping:
            await db.whatsapp_integrations.update_one(
                {"_id": organization_id},
                {"$set": {
                    "integration_status": "authentication_failed",
                    "status_label": INTEGRATION_STATUS_LABELS["authentication_failed"],
                    "status_reason": "WhatsApp API credential is missing or unreadable.",
                    "connection_status": "unconfigured",
                    "verified": False,
                    "sync_error": "missing_credential",
                    "updated_at": now,
                }, "$unset": {"sync_lease_token": "", "sync_lease_until": ""}},
            )
            mapping = await db.whatsapp_integrations.find_one({"_id": organization_id})
        return integration_readiness_summary(org, mapping)

    expires_at = mapping.get("sync_expires_at")
    if (
        not force
        and not mapping.get("sync_needed")
        and isinstance(mapping.get("event_registry"), list)
        and expires_at is not None
        and utc(expires_at) > utc(now)
    ):
        return integration_readiness_summary(org, mapping)

    lease_token = uuid4().hex
    cred_version = mapping.get("credential_version")
    leased = await db.whatsapp_integrations.find_one_and_update(
        {
            "_id": organization_id,
            "credential_version": cred_version,
            "$or": [
                {"sync_lease_until": None},
                {"sync_lease_until": {"$exists": False}},
                {"sync_lease_until": {"$lte": now}},
            ],
        },
        {"$set": {"sync_lease_token": lease_token, "sync_lease_until": now + timedelta(seconds=30)}},
    )
    if not leased:
        return integration_readiness_summary(org, mapping)

    patch: dict
    unset_fields: dict = {"sync_lease_token": "", "sync_lease_until": ""}
    try:
        if client is not None:
            health = await client.health(mapping, secret)
            events_resp = await client.events(mapping, secret)
        else:
            async with wa_client.platform_http() as http:
                api_client = WhatsAppClient(http)
                health = await api_client.health(mapping, secret)
                events_resp = await api_client.events(mapping, secret)
    except PlatformError as err:
        if err.status_code in (401, 403):
            patch = {
                "integration_status": "authentication_failed",
                "status_label": INTEGRATION_STATUS_LABELS["authentication_failed"],
                "status_reason": f"Central platform rejected credentials (HTTP {err.status_code}).",
                "connection_status": "authentication_failed",
                "verified": False,
                "sync_error": f"http_{err.status_code}",
                "last_synced_at": now,
                "sync_expires_at": now + timedelta(seconds=interval),
                "sync_needed": False,
                "updated_at": now,
            }
        else:
            patch = {
                "integration_status": "central_platform_unavailable",
                "status_label": INTEGRATION_STATUS_LABELS["central_platform_unavailable"],
                "status_reason": "Central WhatsApp platform is temporarily unavailable.",
                "connection_status": "unavailable",
                "sync_error": f"http_{err.status_code}" if err.status_code else "platform_error",
                "last_synced_at": now,
                "sync_expires_at": now + timedelta(seconds=min(60, interval)),
                "updated_at": now,
            }
    except httpx.TransportError:
        patch = {
            "integration_status": "central_platform_unavailable",
            "status_label": INTEGRATION_STATUS_LABELS["central_platform_unavailable"],
            "status_reason": "Could not reach central WhatsApp platform.",
            "connection_status": "unavailable",
            "sync_error": "transport_error",
            "last_synced_at": now,
            "sync_expires_at": now + timedelta(seconds=min(60, interval)),
            "updated_at": now,
        }
    else:
        if (
            mapping.get("encrypted_api_key")
            and health.get("external_tenant_id") is not None
            and health.get("external_tenant_id") != mapping["external_tenant_id"]
        ):
            patch = {
                "integration_status": "authentication_failed",
                "status_label": INTEGRATION_STATUS_LABELS["authentication_failed"],
                "status_reason": "External tenant ID returned by central platform does not match configured ID.",
                "connection_status": "authentication_failed",
                "verified": False,
                "sync_error": "external_tenant_mismatch",
                "last_synced_at": now,
                "sync_expires_at": now + timedelta(seconds=interval),
                "sync_needed": False,
                "updated_at": now,
            }
        elif not (health.get("available") and health.get("whatsapp_enabled") and health.get("whatsapp_configured")):
            patch = {
                "integration_status": "central_platform_unavailable",
                "status_label": INTEGRATION_STATUS_LABELS["central_platform_unavailable"],
                "status_reason": "Central WhatsApp tenant is currently unavailable or unconfigured.",
                "connection_status": "unavailable",
                "verified": False,
                "sync_error": "tenant_unconfigured",
                "last_synced_at": now,
                "sync_expires_at": now + timedelta(seconds=min(60, interval)),
                "updated_at": now,
            }
        else:
            patch = _build_sync_outcome(
                org_id=organization_id,
                mapping=mapping,
                events_payload=events_resp,
                now=now,
                sync_interval_seconds=interval,
            )
            if patch.get("verified_at") is None:
                unset_fields["verified_at"] = ""

    await db.whatsapp_integrations.update_one(
        {"_id": organization_id, "sync_lease_token": lease_token, "credential_version": cred_version},
        {"$set": patch, "$unset": unset_fields},
    )
    refreshed = await db.whatsapp_integrations.find_one({"_id": organization_id})
    return integration_readiness_summary(org, refreshed)


async def sync_due_integrations(db, config, client: WhatsAppClient | None, now=None) -> int:
    """Periodically synchronize WhatsApp event registries for active entitled organizations."""
    now = now or utcnow()
    interval = getattr(config, "WHATSAPP_SYNC_INTERVAL_SECONDS", settings.WHATSAPP_SYNC_INTERVAL_SECONDS)
    synced_count = 0
    async for org in db.organizations.find(
        {"settings.feature_whatsapp": True, "status": {"$in": [None, "active"]}},
        {"_id": 1},
    ):
        org_id = str(org["_id"])
        mapping = await db.whatsapp_integrations.find_one(
            {"_id": org_id},
            {"sync_expires_at": 1, "sync_needed": 1, "event_registry": 1},
        )
        if not mapping:
            continue
        expires_at = mapping.get("sync_expires_at")
        needs_sync = (
            mapping.get("sync_needed") is True
            or not isinstance(mapping.get("event_registry"), list)
            or expires_at is None
            or utc(expires_at) <= utc(now)
        )
        if not needs_sync:
            continue
        try:
            await sync_organization_events(
                db, org_id, client=client, force=True, now=now, sync_interval_seconds=interval,
            )
            synced_count += 1
        except Exception:
            logger.warning("WhatsApp periodic sync failed for org=%s", org_id, exc_info=False)
    return synced_count


async def migrate_legacy_whatsapp_integrations(db) -> dict:
    """Safely migrate legacy manual-mapping integrations without deleting historical records.

    - Preserves encrypted/reference credentials, consent, preferences, outbox, and delivery history.
    - Retains legacy `events` and `notification_rules` in `legacy_events` / `legacy_notification_rules`.
    - Marks legacy integrations with `sync_needed=True` so automatic discovery validates them.
    - Leaves legacy `properties` with `whatsapp_enabled=False` untouched to avoid silently
      overriding intentional property opt-outs.
    """
    migrated = 0
    async for doc in db.whatsapp_integrations.find({"integration_status": {"$exists": False}}):
        updates: dict = {"sync_needed": True, "updated_at": utcnow()}
        if isinstance(doc.get("events"), dict) and doc["events"] and "legacy_events" not in doc:
            updates["legacy_events"] = dict(doc["events"])
        if isinstance(doc.get("notification_rules"), list) and "legacy_notification_rules" not in doc:
            updates["legacy_notification_rules"] = list(doc["notification_rules"])
        if doc.get("verified") is True:
            updates["integration_status"] = "ready" if doc.get("events") else "connecting"
        else:
            updates["integration_status"] = "connecting"
        updates["status_label"] = INTEGRATION_STATUS_LABELS[updates["integration_status"]]
        update_op: dict = {"$set": updates}
        if "notification_rules" in doc:
            update_op["$unset"] = {"notification_rules": ""}
        res = await db.whatsapp_integrations.update_one(
            {"_id": doc["_id"], "integration_status": {"$exists": False}},
            update_op,
        )
        if res.modified_count:
            migrated += 1
    return {"migrated_integrations": migrated}

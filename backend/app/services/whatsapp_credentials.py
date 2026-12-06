"""Store tenant credentials as ciphertext, bound to the organization and client code."""
import os
import re
from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from secrets import token_bytes
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
import httpx
from pymongo.errors import DuplicateKeyError

from app.config.settings import settings
from app.services.whatsapp_client import PlatformError, WhatsAppClient, platform_http
from app.utils.helpers import utcnow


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


async def prepare_credential(organization_id, client_code, supplied_key, existing=None):
    if supplied_key is None:
        api_key = resolve_credential(existing)
        if not api_key:
            raise HTTPException(422, "Enter a WhatsApp API key to enable WhatsApp Alerts")
        # Existing environment-backed mappings keep their previously assigned external ID.
        await validate_credential(existing["external_tenant_id"], api_key)
        return None

    api_key = supplied_key.get_secret_value().strip()
    if not api_key or not api_key.isascii() or any(character.isspace() or not character.isprintable() for character in api_key):
        raise HTTPException(422, "Enter a valid WhatsApp API key")
    encrypted = _encrypt(api_key, organization_id, client_code)
    await validate_credential(client_code, api_key)
    return {
        "external_tenant_id": client_code,
        "encrypted_api_key": encrypted,
        "credential_version": uuid4().hex,
        "credential_validated_at": utcnow(),
        "verified": False,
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
            {"$set": prepared, "$unset": {"credential_ref": "", "verified_at": ""}},
        )
    except DuplicateKeyError:
        raise HTTPException(409, "This Client Code already has a WhatsApp integration") from None
    if not changes.matched_count:
        raise HTTPException(409, "The WhatsApp integration changed while you were editing. Refresh and retry.")

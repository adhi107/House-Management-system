"""Client for the central platform's External Integrations v1 API."""
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
from urllib.parse import quote
import re

import httpx

from app.config.settings import settings

PLATFORM_BASE_URL = settings.WHATSAPP_API_BASE_URL


def platform_http():
    return httpx.AsyncClient(base_url=settings.WHATSAPP_API_BASE_URL, timeout=15, follow_redirects=False)



class PlatformError(Exception):
    def __init__(self, *, retryable=False, retry_after=None, status_code=None):
        super().__init__("WhatsApp platform request failed")
        self.retryable = retryable
        self.retry_after = retry_after
        self.status_code = status_code


@dataclass(frozen=True)
class Submission:
    request_id: str | None = None
    message_id: str | None = None
    delivery_status: str | None = None
    request_status: str | None = None
    execution_status: str | None = None
    callback_status: str | None = None
    correlation_id: str | None = None
    error_code: str | None = None

    def metadata(self):
        return {"error_code": self.error_code, **{key: getattr(self, key) for key in (
            "execution_status", "callback_status", "correlation_id",
        ) if getattr(self, key) is not None}}


def optional_text(record, key):
    value = record.get(key)
    if value is not None and (not isinstance(value, str) or len(value) > 256):
        raise PlatformError(retryable=True)
    return value


def lifecycle(record):
    error = record.get("error")
    code = error.get("code") if isinstance(error, dict) else record.get("error_code")
    return {
        **{key: optional_text(record, key) for key in ("execution_status", "callback_status", "correlation_id")},
        "error_code": code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", code) else None,
    }


def retry_delay(value):
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        try:
            return int((parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None


class WhatsAppClient:
    def __init__(self, http: httpx.AsyncClient):
        self.http = http

    @staticmethod
    def envelope(mapping, row, phone, data):
        return {
            "external_tenant_id": mapping["external_tenant_id"],
            "event": row.get("central_event") or mapping["events"][row["event"]],
            "recipient": phone,
            "data": data,
        }

    async def request(self, method, path, secret, *, tenant=None, key=None, body=None):
        headers = {"Authorization": f"Bearer {secret}"}
        if key:
            headers["Idempotency-Key"] = key
        params = {"external_tenant_id": tenant} if tenant else None
        response = await self.http.request(method, path, headers=headers, params=params, json=body)
        if not response.is_success:
            raise PlatformError(
                status_code=response.status_code,
                retryable=response.status_code >= 500 or response.status_code in (408, 429),
                retry_after=retry_delay(response.headers.get("Retry-After")),
            )
        try:
            result = response.json()
        except ValueError:
            raise PlatformError(retryable=True) from None
        if not isinstance(result, dict) or result.get("success") is not True:
            raise PlatformError(retryable=True)
        return result

    async def submit(self, secret, key, envelope):
        try:
            too_large = len(json.dumps(envelope["data"], allow_nan=False).encode()) > 32768
        except ValueError:
            raise PlatformError() from None
        if too_large:
            raise PlatformError()
        result = await self.request("POST", "events", secret, key=key, body=envelope)
        if not optional_text(result, "request_id"):
            raise PlatformError(retryable=True)
        return Submission(request_id=result["request_id"], request_status=optional_text(result, "status"),
                          message_id=optional_text(result, "message_id"),
                          delivery_status=optional_text(result, "delivery_status"), **lifecycle(result))

    async def request_status(self, mapping, secret, request_id):
        result = await self.request(
            "GET", f"requests/{quote(request_id, safe='')}", secret, tenant=mapping["external_tenant_id"],
        )
        request = result.get("request")
        if not isinstance(request, dict) or request.get("request_id") != request_id:
            raise PlatformError(retryable=True)
        return Submission(
            request_id=request["request_id"],
            delivery_status=optional_text(request, "delivery_status"),
            request_status=optional_text(request, "api_status"),
            message_id=optional_text(request, "message_id"), **lifecycle(request),
        )

    async def message_status(self, mapping, secret, message_id):
        result = await self.request(
            "GET", f"messages/{quote(message_id, safe='')}", secret, tenant=mapping["external_tenant_id"],
        )
        message = result.get("message")
        if not isinstance(message, dict) or message.get("message_id") != message_id:
            raise PlatformError(retryable=True)
        return Submission(
            request_id=optional_text(message, "request_id"), message_id=message["message_id"],
            delivery_status=optional_text(message, "status"), **lifecycle(message),
        )

    async def tracking(self, mapping, secret, row):
        if row.get("message_id") and not row.get("request_id"):
            return await self.message_status(mapping, secret, row["message_id"])
        result = await self.request_status(mapping, secret, row["request_id"])
        if result.message_id and not result.delivery_status:
            from dataclasses import replace
            message = await self.message_status(mapping, secret, result.message_id)
            return replace(result, delivery_status=message.delivery_status)
        return result

    async def templates(self, mapping, secret):
        return await self.request("GET", "templates", secret, tenant=mapping["external_tenant_id"])

    async def events(self, mapping, secret):
        result = await self.request("GET", "events", secret, tenant=mapping["external_tenant_id"])
        # Some discovery probes return only success; verification still fails closed.
        events = result.get("events", [])
        if not isinstance(events, list) or any(
            not isinstance(event, dict) or not isinstance(event.get("event_name"), str)
            or not isinstance(event.get("input_schema", {}), dict) for event in events
        ):
            raise PlatformError()
        return result

    async def usage(self, mapping, secret):
        return await self.request("GET", "usage", secret, tenant=mapping["external_tenant_id"])

    async def health(self, mapping, secret):
        return await self.request("GET", "status", secret, tenant=mapping["external_tenant_id"])

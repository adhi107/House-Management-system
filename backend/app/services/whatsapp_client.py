"""Client for the central platform's External Integrations v1 API."""
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
from urllib.parse import quote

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
            "event": mapping["events"][row["event"]],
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
        if not result.get("request_id"):
            raise PlatformError(retryable=True)
        return Submission(request_id=result["request_id"], request_status=result.get("status"))

    async def request_status(self, mapping, secret, request_id):
        result = await self.request(
            "GET", f"requests/{quote(request_id, safe='')}", secret, tenant=mapping["external_tenant_id"],
        )
        request = result.get("request")
        if not isinstance(request, dict) or request.get("request_id") != request_id:
            raise PlatformError(retryable=True)
        return Submission(
            request_id=request["request_id"],
            delivery_status=request.get("delivery_status"),
            request_status=request.get("api_status"),
        )

    async def message_status(self, mapping, secret, message_id):
        result = await self.request(
            "GET", f"messages/{quote(message_id, safe='')}", secret, tenant=mapping["external_tenant_id"],
        )
        message = result.get("message")
        if not isinstance(message, dict) or message.get("message_id") != message_id:
            raise PlatformError(retryable=True)
        return Submission(
            request_id=message.get("request_id"), message_id=message["message_id"],
            delivery_status=message.get("status"),
        )

    async def tracking(self, mapping, secret, row):
        if row.get("message_id"):
            return await self.message_status(mapping, secret, row["message_id"])
        return await self.request_status(mapping, secret, row["request_id"])

    async def templates(self, mapping, secret):
        return await self.request("GET", "templates", secret, tenant=mapping["external_tenant_id"])

    async def events(self, mapping, secret):
        return await self.request("GET", "events", secret, tenant=mapping["external_tenant_id"])

    async def usage(self, mapping, secret):
        return await self.request("GET", "usage", secret, tenant=mapping["external_tenant_id"])

    async def health(self, mapping, secret):
        return await self.request("GET", "status", secret, tenant=mapping["external_tenant_id"])

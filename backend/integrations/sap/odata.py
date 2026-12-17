"""Async SAP OData V2 & V4 HTTP transport with pagination, rate limiting, and retries."""

import asyncio
import hashlib
import json
import time
from enum import StrEnum
from typing import Any
from urllib.parse import quote

import httpx
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.core.exceptions import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderSchemaError,
)
from backend.core.logging import get_logger

logger = get_logger(__name__)


class ODataVersion(StrEnum):
    """Supported SAP OData protocol versions."""

    V2 = "V2"
    V4 = "V4"


class _TransientODataError(ProviderError):
    """Internal retryable HTTP 429/5xx or transport error."""


def hash_raw_payload(record: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 hash of a raw SAP JSON record."""
    encoded = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def encode_odata_literal(value: str) -> str:
    """URL-encode special characters (e.g. '+') inside OData filter string literals."""
    escaped = value.replace("'", "''")
    return quote(escaped, safe="")


class AsyncRateLimiter:
    """Simple async interval rate limiter protecting sandbox/live SAP quotas."""

    def __init__(self, requests_per_second: float) -> None:
        self._min_interval = 1.0 / requests_per_second
        self._lock = asyncio.Lock()
        self._last_call = 0.0

    async def acquire(self) -> None:
        """Wait until the next request slot is available."""
        async with self._lock:
            now = time.monotonic()
            wait_for = self._min_interval - (now - self._last_call)
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            self._last_call = time.monotonic()


class SAPODataClient:
    """Async OData V2 and V4 client built on httpx with strict error mapping."""

    def __init__(
        self,
        *,
        base_url: str,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 15.0,
        rate_limit_rps: float = 2.0,
        max_attempts: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/") + "/"
        self._default_headers: dict[str, str] = {
            "Accept": "application/json",
            **(headers or {}),
        }
        self._timeout = httpx.Timeout(timeout_seconds)
        self._limiter = AsyncRateLimiter(rate_limit_rps)
        self._max_attempts = max_attempts
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._csrf_token: str | None = None

    async def __aenter__(self) -> "SAPODataClient":
        self._get_client()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                headers=self._default_headers,
                timeout=self._timeout,
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        """Close underlying HTTP connection pool."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _resolve_target(self, path_or_url: str) -> str:
        """Resolve full URLs, host-relative /sap/... paths, or relative service paths."""
        if path_or_url.startswith(("http://", "https://")):
            return path_or_url
        cleaned = path_or_url.lstrip("/")
        if cleaned.startswith("sap/"):
            return f"{self._base_url}{cleaned}"
        return f"{self._base_url}{cleaned}"

    async def _request_with_retry(
        self,
        method: str,
        path_or_url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        client = self._get_client()
        target_url = self._resolve_target(path_or_url)
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(self._max_attempts),
                wait=wait_exponential(multiplier=0.2, min=0.2, max=4.0),
                retry=retry_if_exception_type(_TransientODataError),
                reraise=True,
            ):
                with attempt:
                    await self._limiter.acquire()
                    try:
                        response = await client.request(
                            method,
                            target_url,
                            params=params,
                            headers=headers,
                            json=json_body,
                        )
                    except httpx.TransportError as exc:
                        raise _TransientODataError(f"SAP transport failure: {exc}") from exc

                    if response.status_code in (401, 403):
                        raise ProviderAuthError(
                            f"SAP authorization failed ({response.status_code}) on {path_or_url}"
                        )
                    if response.status_code == 429:
                        raise _TransientODataError(f"SAP rate limited (429) on {path_or_url}")
                    if response.status_code >= 500:
                        raise _TransientODataError(
                            f"SAP server error ({response.status_code}) on {path_or_url}"
                        )
                    if response.status_code >= 400:
                        msg = (
                            f"SAP HTTP {response.status_code} on {path_or_url}: "
                            f"{response.text[:300]}"
                        )
                        raise ProviderError(msg)
                    return response
        except _TransientODataError as exc:
            if "429" in str(exc):
                raise ProviderRateLimitError(str(exc)) from exc
            raise ProviderError(str(exc)) from exc
        raise ProviderError("Unexpected retry termination")  # pragma: no cover

    async def fetch_collection(
        self,
        service_path: str,
        entity_set: str,
        *,
        version: ODataVersion,
        top: int = 50,
        max_records: int = 200,
        select: tuple[str, ...] = (),
        expand: tuple[str, ...] = (),
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch paginated OData V2 or V4 entity collection capped at max_records."""
        params: dict[str, str] = {"$top": str(min(top, max_records))}
        if version == ODataVersion.V2:
            params["$format"] = "json"
        if select:
            params["$select"] = ",".join(select)
        if expand:
            params["$expand"] = ",".join(expand)
        if filter_expr:
            params["$filter"] = filter_expr

        next_url: str | None = f"{service_path.rstrip('/')}/{entity_set.lstrip('/')}"
        first_request = True
        collected: list[dict[str, Any]] = []

        while next_url is not None and len(collected) < max_records:
            response = await self._request_with_retry(
                "GET",
                next_url,
                params=params if first_request else None,
            )
            first_request = False
            try:
                payload = response.json()
            except ValueError as exc:
                raise ProviderSchemaError(f"Invalid JSON returned by {next_url}") from exc
            if not isinstance(payload, dict):
                raise ProviderSchemaError(f"Expected JSON object from {next_url}")

            page_items, next_url = _extract_odata_page(payload, version=version)
            collected.extend(page_items)

        return collected[:max_records]

    async def fetch_csrf_token(self, service_path: str) -> str:
        """Fetch and cache X-CSRF-Token for mutating requests on live SAP tenants."""
        response = await self._request_with_retry(
            "GET",
            service_path,
            headers={"x-csrf-token": "Fetch"},
        )
        token = response.headers.get("x-csrf-token")
        if not isinstance(token, str) or not token:
            raise ProviderAuthError("SAP did not return an x-csrf-token header")
        self._csrf_token = token
        return token

    async def post_entity(
        self,
        service_path: str,
        entity_set: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        """POST a new entity using a fetched CSRF token (live SAP tenants only)."""
        token = self._csrf_token or await self.fetch_csrf_token(service_path)
        url = f"{service_path.rstrip('/')}/{entity_set.lstrip('/')}"
        response = await self._request_with_retry(
            "POST",
            url,
            headers={"x-csrf-token": token, "Content-Type": "application/json"},
            json_body=body,
        )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderSchemaError(f"Invalid JSON returned by POST {url}") from exc
        if not isinstance(payload, dict):
            raise ProviderSchemaError(f"Expected JSON object returned by POST {url}")
        return payload


def _extract_odata_page(
    payload: dict[str, Any],
    *,
    version: ODataVersion,
) -> tuple[list[dict[str, Any]], str | None]:
    """Normalize OData V2 (d.results / __next) and V4 (value / @odata.nextLink) envelopes."""
    if version == ODataVersion.V2:
        d_block = payload.get("d")
        if not isinstance(d_block, dict):
            raise ProviderSchemaError("OData V2 payload missing 'd' object envelope")
        results = d_block.get("results")
        if not isinstance(results, list):
            raise ProviderSchemaError("OData V2 'd' envelope missing 'results' list")
        next_link = d_block.get("__next")
        return [item for item in results if isinstance(item, dict)], (
            str(next_link) if next_link else None
        )

    results_v4 = payload.get("value")
    if not isinstance(results_v4, list):
        raise ProviderSchemaError("OData V4 payload missing 'value' list")
    next_link_v4 = payload.get("@odata.nextLink")
    return [item for item in results_v4 if isinstance(item, dict)], (
        str(next_link_v4) if next_link_v4 else None
    )

"""Async API client for Mister Download Manager's Remote Control HTTP API."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import urlencode

import aiohttp

from .const import MAX_TORRENT_BYTES, REQUEST_TIMEOUT_SECONDS

_HEX_INFOHASH_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_BASE32_INFOHASH_RE = re.compile(r"^[A-Za-z2-7]{32}$")
_NEWLINE_RE = re.compile(r"[\r\n]+")


class MdmApiError(Exception):
    """Base error raised by the Mister Download Manager API client."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
        body: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.body = body


class MdmConnectionError(MdmApiError):
    """Raised when MDM cannot be reached or refuses the host."""


class MdmAuthError(MdmApiError):
    """Raised when the stored Bearer token is rejected or unpaired."""


class MdmPairingError(MdmApiError):
    """Raised when pairing with an 8-digit code fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
        body: dict[str, Any] | None = None,
        tries_left: int | None = None,
    ) -> None:
        super().__init__(message, code=code, status=status, body=body)
        self.tries_left = tries_left


def normalize_base_url(url: str) -> str:
    """Normalize a user-provided MDM remote control URL."""
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        return ""
    if "://" not in cleaned:
        cleaned = f"https://{cleaned}"
    return cleaned


def normalize_download_url(url: str) -> str:
    """Normalize a download URL, magnet link, or bare BitTorrent infohash."""
    cleaned = _NEWLINE_RE.sub("", url).strip()
    if not cleaned:
        return ""
    if _HEX_INFOHASH_RE.fullmatch(cleaned):
        return f"magnet:?xt=urn:btih:{cleaned.lower()}"
    if _BASE32_INFOHASH_RE.fullmatch(cleaned):
        return f"magnet:?xt=urn:btih:{cleaned.upper()}"
    return cleaned


class MdmApiClient:
    """Client for Mister Download Manager's native Remote Control HTTPS API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str,
        token: str | None = None,
    ) -> None:
        self._session = session
        self._base_url = normalize_base_url(base_url)
        self._token = token

    @property
    def base_url(self) -> str:
        """Return the normalized base URL."""
        return self._base_url

    @property
    def token(self) -> str | None:
        """Return the active bearer token."""
        return self._token

    def set_token(self, token: str) -> None:
        """Update the bearer token."""
        self._token = token

    def _headers(
        self, extra: dict[str, str] | None = None, *, auth: bool = True
    ) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if auth and self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        if extra:
            headers.update(extra)
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_data: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        extra_headers: dict[str, str] | None = None,
        auth: bool = True,
        pairing: bool = False,
    ) -> Any:
        url = f"{self._base_url}{path}"
        headers = self._headers(extra_headers, auth=auth)
        timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)

        try:
            async with self._session.request(
                method,
                url,
                json=json_data,
                data=raw_body,
                headers=headers,
                timeout=timeout,
            ) as resp:
                if resp.status == 204:
                    return None

                payload: dict[str, Any] | None = None
                text = await resp.text()
                if text:
                    try:
                        parsed = json.loads(text)
                        if isinstance(parsed, dict):
                            payload = parsed
                    except ValueError:
                        payload = None

                if resp.status == 401:
                    raise MdmAuthError(
                        "Device is not paired or token was revoked",
                        code=(payload or {}).get("code", "not-paired"),
                        status=resp.status,
                        body=payload,
                    )

                if resp.status == 421:
                    raise MdmConnectionError(
                        "MDM refused the Host header (use the server IP or add hostname to MDM_REMOTE_HOSTS)",
                        code=(payload or {}).get("code", "unknown-host"),
                        status=resp.status,
                        body=payload,
                    )

                if pairing and resp.status in (403, 410, 429):
                    code = (payload or {}).get("code")
                    left = (payload or {}).get("left")
                    raise MdmPairingError(
                        (payload or {}).get("error", f"Pairing failed ({resp.status})"),
                        code=code,
                        status=resp.status,
                        body=payload,
                        tries_left=left if isinstance(left, int) else None,
                    )

                if resp.status == 403 and (payload or {}).get("code") == "wrong-kind":
                    raise MdmAuthError(
                        "Token belongs to a peer MDM instead of a browser/remote client",
                        code="wrong-kind",
                        status=resp.status,
                        body=payload,
                    )

                if resp.status >= 500:
                    raise MdmConnectionError(
                        (payload or {}).get("error", f"MDM server error ({resp.status})"),
                        code=(payload or {}).get("code"),
                        status=resp.status,
                        body=payload,
                    )

                if resp.status >= 400 or (payload is not None and bool(payload.get("error"))):
                    code = (payload or {}).get("code")
                    msg = (payload or {}).get("error") or text or f"HTTP {resp.status}"
                    raise MdmApiError(msg, code=code, status=resp.status, body=payload)

                return payload if payload is not None else {}

        except MdmApiError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise MdmConnectionError(f"Unable to reach MDM at {self._base_url}: {err}") from err

    async def pair(self, code: str, device_name: str = "Home Assistant") -> dict[str, Any]:
        """Pair with MDM using a one-time 8-digit pairing code."""
        result = await self._request(
            "POST",
            "/api/pair",
            json_data={"code": code.strip(), "name": device_name.strip() or "Home Assistant"},
            auth=False,
            pairing=True,
        )
        token = result.get("token")
        if not token:
            raise MdmPairingError("MDM did not return an authentication token", body=result)
        self._token = token
        return result

    async def get_list(self) -> dict[str, Any]:
        """Fetch the full download list, total speed, free disk space, categories, and queues."""
        return await self._request("GET", "/api/list")

    async def add_download(
        self,
        url: str,
        *,
        category: str = "",
        queue: str = "",
        start: bool = True,
    ) -> dict[str, Any]:
        """Add an HTTP(S)/FTP URL, video page URL, magnet link, or bare infohash."""
        cleaned_url = normalize_download_url(url)
        if not cleaned_url:
            raise MdmApiError("Download URL cannot be empty", code="bad-address")
        payload: dict[str, Any] = {
            "url": cleaned_url,
            "start": bool(start),
        }
        if category:
            payload["category"] = category
        if queue:
            payload["queue"] = queue
        return await self._request("POST", "/api/add", json_data=payload)

    async def add_torrent(
        self,
        torrent_bytes: bytes,
        *,
        category: str = "",
        queue: str = "",
        start: bool = True,
    ) -> dict[str, Any]:
        """Upload raw .torrent file bytes to MDM."""
        if not torrent_bytes or torrent_bytes[:1] != b"d":
            raise MdmApiError("Uploaded data is not a valid .torrent file", code="not-a-torrent")
        if len(torrent_bytes) > MAX_TORRENT_BYTES:
            raise MdmApiError("Torrent file exceeds the 10 MB limit", code="torrent-too-large")

        query = urlencode(
            {
                "category": category or "",
                "queue": queue or "",
                "start": "true" if start else "false",
            }
        )
        return await self._request(
            "POST",
            f"/api/torrent?{query}",
            raw_body=torrent_bytes,
            extra_headers={"Content-Type": "application/x-bittorrent"},
        )

    async def act(self, action: str, ids: list[int]) -> dict[str, Any]:
        """Run an action ('pause', 'start', 'remove', 'delete') on download IDs."""
        if action not in ("pause", "start", "remove", "delete"):
            raise MdmApiError(f"Unsupported action: {action}", code="bad-action")
        if not ids:
            return {"done": [], "skipped": []}
        return await self._request(
            "POST",
            "/api/act",
            json_data={"action": action, "ids": [int(i) for i in ids]},
        )

    async def set_queue(self, name: str, start: bool) -> dict[str, Any]:
        """Start or stop a named MDM queue."""
        return await self._request(
            "POST",
            "/api/queue",
            json_data={"name": name, "start": bool(start)},
        )

    async def forget(self) -> None:
        """Unpair this device from MDM."""
        await self._request("POST", "/api/forget")

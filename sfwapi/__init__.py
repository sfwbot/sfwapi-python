"""SFW API client: nudity detection with four content levels, art and adult-object flags, optional policy.

    from sfwapi import SfwApi
    api = SfwApi(api_key="sk_live_...")
    r = api.analyze_url("https://example.com/photo.jpg", policy={"block_level": 2})
    r["nudity"]["level"], r["policy"]["blocked"]

Sync (`SfwApi`) and async (`AsyncSfwApi`) clients share the same methods. Failed requests are never charged.
"""
from __future__ import annotations

import json
import time
from typing import Any, Optional, Union

import httpx

__all__ = ["SfwApi", "AsyncSfwApi", "SfwApiError", "LEVELS", "CUTOFF"]
__version__ = "0.1.1"

LEVELS = {0: "Everyday", 1: "Revealing", 2: "Implied Nudity", 3: "Explicit"}
CUTOFF = 50.0
_RETRY_STATUSES = {429, 503, 504}


class SfwApiError(Exception):
    def __init__(self, status: int, type_: str, code: str, message: str, request_id: str = "", doc_url: str = "", details: Optional[dict] = None):
        super().__init__(f"{code}: {message}")
        self.status, self.type, self.code, self.message = status, type_, code, message
        self.request_id, self.doc_url, self.details = request_id, doc_url, details or {}


def _options(max_frames: Optional[int], include_frames: bool, policy: Optional[dict]) -> dict:
    out: dict[str, Any] = {}
    if max_frames is not None:
        out["max_frames"] = max_frames
    if include_frames:
        out["include_frames"] = True
    if policy:
        out["policy"] = policy
    return out


def _form_options(opts: dict) -> dict[str, str]:
    form: dict[str, str] = {}
    if "max_frames" in opts:
        form["max_frames"] = str(opts["max_frames"])
    if opts.get("include_frames"):
        form["include_frames"] = "true"
    if "policy" in opts:
        form["policy"] = json.dumps(opts["policy"])
    return form


def _raise(res: httpx.Response) -> None:
    try:
        err = res.json().get("error", {})
    except Exception:  # noqa: BLE001
        err = {}
    raise SfwApiError(res.status_code, err.get("type", "api_error"), err.get("code", "internal_error"), err.get("message", f"HTTP {res.status_code}"),
                      err.get("request_id", res.headers.get("x-request-id", "")), err.get("doc_url", ""), err.get("details"))


class _Base:
    def __init__(self, api_key: str, base_url: str = "https://api.sfwapi.dev", max_retries: int = 2, timeout: float = 90.0):
        if not api_key:
            raise ValueError("api_key is required")
        self._headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json", "User-Agent": f"sfwapi-python/{__version__}"}
        self._base = base_url.rstrip("/")
        self._max_retries = max_retries
        self._timeout = timeout


class SfwApi(_Base):
    def __init__(self, api_key: str, **kw: Any):
        super().__init__(api_key, **kw)
        self._client = httpx.Client(base_url=self._base, headers=self._headers, timeout=self._timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SfwApi":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _request(self, method: str, path: str, *, json_body: Optional[dict] = None, files: Optional[dict] = None, data: Optional[dict] = None) -> dict:
        attempt = 0
        while True:
            res = self._client.request(method, path, json=json_body, files=files, data=data)
            if res.is_success:
                return res.json()
            if res.status_code in _RETRY_STATUSES and attempt < self._max_retries and files is None:
                attempt += 1
                time.sleep(min(10.0, float(res.headers.get("retry-after", "1") or 1)))
                continue
            _raise(res)

    def analyze_url(self, url: str, *, max_frames: Optional[int] = None, include_frames: bool = False, policy: Optional[dict] = None) -> dict:
        """Analyse media at a public URL (our servers download it; nothing is stored)."""
        return self._request("POST", "/v1/analyze", json_body={"url": url, **_options(max_frames, include_frames, policy)})

    def analyze_bytes(self, data: Union[bytes, bytearray], *, max_frames: Optional[int] = None, include_frames: bool = False, policy: Optional[dict] = None) -> dict:
        """Analyse raw bytes as a multipart upload."""
        return self._request("POST", "/v1/analyze", files={"file": ("upload", bytes(data))}, data=_form_options(_options(max_frames, include_frames, policy)))

    def analyze_file(self, path: str, **kw: Any) -> dict:
        with open(path, "rb") as f:
            return self.analyze_bytes(f.read(), **kw)

    def me(self) -> dict:
        return self._request("GET", "/v1/me")

    def usage(self) -> dict:
        return self._request("GET", "/v1/usage")


class AsyncSfwApi(_Base):
    def __init__(self, api_key: str, **kw: Any):
        super().__init__(api_key, **kw)
        self._client = httpx.AsyncClient(base_url=self._base, headers=self._headers, timeout=self._timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "AsyncSfwApi":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _request(self, method: str, path: str, *, json_body: Optional[dict] = None, files: Optional[dict] = None, data: Optional[dict] = None) -> dict:
        import asyncio

        attempt = 0
        while True:
            res = await self._client.request(method, path, json=json_body, files=files, data=data)
            if res.is_success:
                return res.json()
            if res.status_code in _RETRY_STATUSES and attempt < self._max_retries and files is None:
                attempt += 1
                await asyncio.sleep(min(10.0, float(res.headers.get("retry-after", "1") or 1)))
                continue
            _raise(res)

    async def analyze_url(self, url: str, *, max_frames: Optional[int] = None, include_frames: bool = False, policy: Optional[dict] = None) -> dict:
        return await self._request("POST", "/v1/analyze", json_body={"url": url, **_options(max_frames, include_frames, policy)})

    async def analyze_bytes(self, data: Union[bytes, bytearray], *, max_frames: Optional[int] = None, include_frames: bool = False, policy: Optional[dict] = None) -> dict:
        return await self._request("POST", "/v1/analyze", files={"file": ("upload", bytes(data))}, data=_form_options(_options(max_frames, include_frames, policy)))

    async def me(self) -> dict:
        return await self._request("GET", "/v1/me")

    async def usage(self) -> dict:
        return await self._request("GET", "/v1/usage")

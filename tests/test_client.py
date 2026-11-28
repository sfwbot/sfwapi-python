import asyncio
import json

import httpx
import pytest

from sfwapi import AsyncSfwApi, SfwApi, SfwApiError

OK = {"id": "an_1", "nudity": {"level": 0, "scores": {"revealing": 1, "implied_nudity": 0, "explicit": 0}}, "usage": {"credits": 1, "balance": 9}}
ERROR = {"error": {"type": "billing_error", "code": "insufficient_credits", "message": "No credits left", "doc_url": "https://sfwapi.dev/docs/errors#insufficient_credits", "request_id": "req_1"}}


def client(handler):
    api = SfwApi(api_key="sk_live_x", base_url="https://api.test/")
    api._client = httpx.Client(base_url="https://api.test", headers=api._headers, transport=httpx.MockTransport(handler))
    return api


def test_analyze_url_sends_the_key_and_the_options():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=OK)

    r = client(handler).analyze_url("https://e.com/a.png", max_frames=3, include_frames=True, policy={"block_level": 2})
    assert r["nudity"]["level"] == 0
    assert str(seen[0].url) == "https://api.test/v1/analyze"
    assert seen[0].headers["authorization"] == "Bearer sk_live_x"
    assert json.loads(seen[0].content) == {"url": "https://e.com/a.png", "max_frames": 3, "include_frames": True, "policy": {"block_level": 2}}


def test_analyze_bytes_uploads_multipart_with_form_options():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=OK)

    client(handler).analyze_bytes(b"\x89PNG", max_frames=2, policy={"block_level": 1})
    body = seen[0].content
    assert seen[0].headers["content-type"].startswith("multipart/form-data")
    assert b"\x89PNG" in body and b'name="max_frames"' in body and b'{"block_level": 1}' in body


def test_error_envelope_becomes_sfwapierror():
    with pytest.raises(SfwApiError) as e:
        client(lambda request: httpx.Response(402, json=ERROR)).me()
    assert (e.value.status, e.value.code, e.value.request_id) == (402, "insufficient_credits", "req_1")
    assert e.value.doc_url.endswith("#insufficient_credits")


def test_retries_429_then_succeeds_and_does_not_retry_uploads():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, json={"error": {"code": "rate_limited", "message": "slow down"}}, headers={"retry-after": "0"})
        return httpx.Response(200, json=OK)

    assert client(handler).usage() == OK
    assert len(calls) == 2

    calls.clear()
    with pytest.raises(SfwApiError):
        client(handler).analyze_bytes(b"x")
    assert len(calls) == 1


def test_async_client_has_the_same_behaviour():
    async def run():
        api = AsyncSfwApi(api_key="sk_live_x")
        api._client = httpx.AsyncClient(base_url="https://api.test", headers=api._headers, transport=httpx.MockTransport(lambda request: httpx.Response(200, json=OK)))
        async with api:
            return await api.analyze_url("https://e.com/a.png")

    assert asyncio.run(run()) == OK


def test_api_key_is_required():
    with pytest.raises(ValueError):
        SfwApi(api_key="")

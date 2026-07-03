"""Tests for the OpenRouter key-injecting reverse proxy (app.py).

Driven through the ASGI app with httpx.ASGITransport. The upstream
(openrouter.ai) is faked by swapping the module-level ``client`` for one
backed by httpx.MockTransport, so no real network is touched. Async tests use
``asyncio.run`` wrappers to avoid needing a pytest-asyncio config.

Deps: pytest + httpx only (both already available via the runner venv /
starlette). No extra requirements-test file needed.
"""

import asyncio
import sys
from pathlib import Path

import httpx
import pytest

# app.py sits one directory up from this tests/ dir and is not a package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# app.py pins starlette 0.37.2 (proxy/Dockerfile) which accepts the
# ``on_shutdown=`` kwarg. The runner venv used to run these tests carries a
# newer starlette (1.x) that dropped it in favour of ``lifespan``. Downgrading
# the shared venv would break the runner's own suite, and production code must
# not change, so we install a *test-only* shim: a Starlette subclass that
# accepts (and ignores) the shutdown hook. This lets app.py import unmodified
# and exercises its real routes + handlers. See "untestable notes" in the PR.
import starlette.applications as _sapp  # noqa: E402


class _CompatStarlette(_sapp.Starlette):  # pragma: no cover - shim plumbing
    def __init__(self, *args, on_shutdown=None, on_startup=None, **kwargs):
        super().__init__(*args, **kwargs)


_sapp.Starlette = _CompatStarlette

import app as proxy_app  # noqa: E402


def _asgi_request(method: str, path: str, headers: dict | None = None) -> httpx.Response:
    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=proxy_app.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as c:
            return await c.request(method, path, headers=headers or {})

    return asyncio.run(go())


class _FakeUpstreamResponse:
    """A streaming-style upstream response the proxy can pass through.

    httpx.MockTransport eagerly reads the body, which collides with the
    proxy's ``client.send(req, stream=True)`` + ``aiter_raw()`` pass-through
    (StreamConsumed). So we hand back a hand-rolled response that supports the
    exact surface app.proxy touches: status_code, headers, aiter_raw, aclose.
    """

    def __init__(self, status_code: int, body: bytes = b"{}") -> None:
        self.status_code = status_code
        self.headers = httpx.Headers({"content-type": "application/json"})
        self._body = body

    async def aiter_raw(self):
        yield self._body

    async def aclose(self) -> None:
        return None


def _install_upstream(handler) -> None:
    """Patch the proxy's outbound client.send with a fake upstream.

    ``handler(request) -> _FakeUpstreamResponse`` is invoked per send call
    (the retry loop calls send more than once). build_request stays real, so
    header stripping / key injection are exercised for real.
    """

    async def fake_send(request, *, stream: bool = False):
        return handler(request)

    proxy_app.client.send = fake_send


def test_inbound_authorization_replaced_with_proxy_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(proxy_app, "API_KEY", "proxy-secret")
    seen: dict = {}

    def handler(request: httpx.Request) -> _FakeUpstreamResponse:
        seen["auth"] = request.headers.get("authorization")
        seen["url"] = str(request.url)
        return _FakeUpstreamResponse(200, b'{"ok": true}')

    _install_upstream(handler)

    resp = _asgi_request(
        "GET", "/v1/models", headers={"Authorization": "Bearer inbound-leak"}
    )
    assert resp.status_code == 200
    # Inbound key was stripped and replaced with the proxy's own key.
    assert seen["auth"] == "Bearer proxy-secret"
    assert "inbound-leak" not in seen["auth"]
    # Forwarded to the OpenRouter base, preserving the /v1 path.
    assert seen["url"] == "https://openrouter.ai/api/v1/models"


def test_non_v1_path_404() -> None:
    resp = _asgi_request("GET", "/not-v1/whatever")
    assert resp.status_code == 404


def test_healthz_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy_app, "API_KEY", "k")
    resp = _asgi_request("GET", "/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "key_configured": True}


def test_missing_key_returns_500(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy_app, "API_KEY", "")
    resp = _asgi_request("GET", "/v1/models")
    assert resp.status_code == 500
    assert "not configured" in resp.json()["error"]


def test_429_retried_then_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy_app, "API_KEY", "proxy-secret")
    # Avoid real backoff delays.
    async def _no_sleep(_seconds) -> None:
        return None

    monkeypatch.setattr(proxy_app.asyncio, "sleep", _no_sleep)

    calls = {"n": 0}

    def handler(request: httpx.Request) -> _FakeUpstreamResponse:
        calls["n"] += 1
        if calls["n"] == 1:
            return _FakeUpstreamResponse(429, b'{"error": "rate limited"}')
        return _FakeUpstreamResponse(200, b'{"ok": true}')

    _install_upstream(handler)

    resp = _asgi_request("POST", "/v1/chat/completions")
    assert resp.status_code == 200
    assert calls["n"] == 2  # first 429 retried, second succeeded

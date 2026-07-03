"""Reverse proxy that injects the OpenRouter API key.

Listens on :8000 and forwards any /v1/* request to
https://openrouter.ai/api/v1/*, adding `Authorization: Bearer $OPENROUTER_API_KEY`.
Any inbound Authorization header is stripped so callers never need (or can leak)
the real key. SSE / streaming responses are passed through unbuffered.
"""

import asyncio
import os

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

OPENROUTER_BASE = "https://openrouter.ai/api"
API_KEY = os.environ.get("OPENROUTER_API_KEY", "")

# Hop-by-hop headers plus auth/host that must not be forwarded verbatim.
STRIP_REQUEST_HEADERS = {
    "authorization",
    "host",
    "content-length",
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}
STRIP_RESPONSE_HEADERS = {
    "content-length",
    "content-encoding",
    "connection",
    "keep-alive",
    "transfer-encoding",
}

client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=10.0))


async def _close_client() -> None:
    await client.aclose()


async def healthz(request):
    return JSONResponse({"status": "ok", "key_configured": bool(API_KEY)})


async def proxy(request):
    if not API_KEY:
        return JSONResponse(
            {"error": "OPENROUTER_API_KEY not configured on proxy"}, status_code=500
        )

    # request.url.path already starts with /v1/...
    upstream_url = f"{OPENROUTER_BASE}{request.url.path}"

    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in STRIP_REQUEST_HEADERS
    }
    headers["Authorization"] = f"Bearer {API_KEY}"

    body = await request.body()

    upstream_req = client.build_request(
        request.method,
        upstream_url,
        headers=headers,
        params=request.query_params,
        content=body,
    )
    upstream_resp = await client.send(upstream_req, stream=True)
    # Retry rate limits with backoff so callers don't hang or abort mid-task.
    for delay in (5, 15, 30):
        if upstream_resp.status_code != 429:
            break
        await upstream_resp.aclose()
        await asyncio.sleep(delay)
        upstream_req = client.build_request(
            request.method,
            upstream_url,
            headers=headers,
            params=request.query_params,
            content=body,
        )
        upstream_resp = await client.send(upstream_req, stream=True)

    resp_headers = {
        k: v
        for k, v in upstream_resp.headers.items()
        if k.lower() not in STRIP_RESPONSE_HEADERS
    }

    return StreamingResponse(
        upstream_resp.aiter_raw(),
        status_code=upstream_resp.status_code,
        headers=resp_headers,
        media_type=upstream_resp.headers.get("content-type"),
        background=BackgroundTask(upstream_resp.aclose),
    )


routes = [
    Route("/healthz", healthz, methods=["GET"]),
    Route("/v1/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]),
]

app = Starlette(routes=routes, on_shutdown=[_close_client])

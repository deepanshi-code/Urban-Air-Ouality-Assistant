"""Tests for HTTP security controls: headers, body limits, rate limiting, CORS, error hygiene."""

from __future__ import annotations

from starlette.testclient import TestClient

from backend import main
from backend.security import RateLimiter


def test_security_headers_present(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    csp = resp.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "'unsafe-inline'" not in csp
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["cache-control"] == "no-store"
    assert "strict-transport-security" in resp.headers


def test_no_wildcard_cors_by_default(client: TestClient) -> None:
    resp = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in resp.headers


def test_oversized_body_rejected(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post("/api/chat", content=b"{" + b" " * 40_000 + b"}", headers={**headers, "Content-Type": "application/json"})
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "payload_too_large"


def test_malformed_json_rejected(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post("/api/profile", content=b"{not json", headers=headers)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_json"
    resp = client.post("/api/profile", json=[1, 2], headers=headers)
    assert resp.status_code == 400


def test_rate_limiter_sliding_window() -> None:
    limiter = RateLimiter(limit=2, window_seconds=10)
    assert limiter.allow("a", now=0)
    assert limiter.allow("a", now=1)
    assert not limiter.allow("a", now=2)
    assert limiter.allow("b", now=2)  # independent keys
    assert limiter.allow("a", now=11)  # window slid


def test_rate_limiter_evicts_stale_keys() -> None:
    limiter = RateLimiter(limit=1, window_seconds=1, max_keys=2)
    for i in range(5):
        limiter.allow(f"k{i}", now=float(i * 10))
    assert len(limiter._hits) <= 3


def test_chat_endpoint_rate_limited(client: TestClient, headers: dict[str, str]) -> None:
    original = main.chat_limiter.limit
    main.chat_limiter.limit = 2
    try:
        codes = [client.post("/api/chat", json={"message": "hi"}, headers=headers).status_code for _ in range(3)]
    finally:
        main.chat_limiter.limit = original
    assert codes == [200, 200, 429]


def test_unknown_api_route_returns_json_404(client: TestClient) -> None:
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_unhandled_errors_do_not_leak_details(monkeypatch) -> None:
    def boom(_client_id: str) -> dict:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(main.storage, "get_profile", boom)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        resp = c.get("/api/profile", headers={"X-Client-Id": "00000000-0000-4000-8000-000000000000"})
    assert resp.status_code == 500
    assert "secret" not in resp.text
    assert resp.json()["error"]["code"] == "internal_error"


def test_client_ip_uses_rightmost_forwarded_entry() -> None:
    from starlette.requests import Request

    def make(headers: list[tuple[bytes, bytes]]) -> Request:
        return Request({"type": "http", "headers": headers, "client": ("10.0.0.1", 1234)})

    spoofed = make([(b"x-forwarded-for", b"1.2.3.4, 203.0.113.7")])
    assert main.client_ip(spoofed) == "203.0.113.7"
    assert main.client_ip(make([])) == "10.0.0.1"


def test_permissions_policy_allows_same_origin_microphone(client: TestClient) -> None:
    policy = client.get("/api/health").headers["permissions-policy"]
    directives = dict(part.strip().split("=", 1) for part in policy.split(","))
    assert directives["microphone"] == "(self)"
    assert directives["camera"] == "()"
    assert directives["geolocation"] == "(self)"
    assert directives["payment"] == "()"


def test_static_asset_cache_header() -> None:
    import asyncio

    from backend.security import SecurityHeadersMiddleware

    sent: list[dict] = []

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})

    async def send(message):
        sent.append(message)

    async def run() -> None:
        mw = SecurityHeadersMiddleware(app)
        await mw({"type": "http", "path": "/assets/app.js"}, None, send)
        await mw({"type": "lifespan"}, None, send)

    asyncio.run(run())
    assert (b"cache-control", b"public, max-age=31536000, immutable") in sent[0]["headers"]

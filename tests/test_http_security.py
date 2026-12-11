import pytest

from v4codemcp.config import AppConfig
from v4codemcp.server import RequestGuard


async def _stub(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


async def _request(guard, query: bytes, host: bytes = b"127.0.0.1:8000", origin: bytes | None = None):
    headers = [(b"host", host)]
    if origin is not None:
        headers.append((b"origin", origin))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/mcp",
        "query_string": query,
        "headers": headers,
    }
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await guard(scope, receive, send)
    return messages[0]["status"]


@pytest.mark.asyncio
async def test_http_request_requires_exactly_one_valid_token():
    guard = RequestGuard(_stub, config=AppConfig(), token="secret")
    assert await _request(guard, b"") == 401
    assert await _request(guard, b"token=wrong") == 401
    assert await _request(guard, b"token=secret&token=secret") == 401
    assert await _request(guard, b"token=secret") == 200


@pytest.mark.asyncio
async def test_exact_allowed_host_and_matching_origin_are_accepted():
    config = AppConfig.model_validate({
        "server": {
            "host": "localhost",
            "port": 8000,
            "allowed_hosts": ["ivette-intertropical-consuelo.ngrok-free.dev"],
        }
    })
    guard = RequestGuard(_stub, config=config, token="secret")
    host = b"ivette-intertropical-consuelo.ngrok-free.dev"
    origin = b"https://ivette-intertropical-consuelo.ngrok-free.dev"
    assert await _request(guard, b"token=secret", host=host, origin=origin) == 200
    assert await _request(guard, b"token=secret", host=b"attacker.example") == 401

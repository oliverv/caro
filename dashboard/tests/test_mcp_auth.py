"""MCP transport authentication.

The live Memlord MCP (https://memlord.collabmind.dev/mcp) is an OAuth
resource server: a cookie-only or raw-session Bearer request gets 401.
These tests pin the contract that ``call_mcp_tool`` performs the OAuth
authorization-code dance and sends ``Authorization: Bearer <jwt>`` (plus
the ``memlord_session`` cookie when a member context exists).
"""

import pytest
from fastapi import FastAPI, Request, Response
from httpx import ASGITransport, AsyncClient

import app.services.mcp_oauth as mcp_oauth
import app.services.memlord_client as memlord_client_module
from app.auth import MemberContext
from app.config import settings


class _Recorder:
    def __init__(self):
        self.mcp_auth_headers: list[str | None] = []
        self.mcp_cookies: list[str] = []
        self.api_key_logins: list[str] = []
        self.session_resumes: list[str] = []


def _build_memlord(recorder: _Recorder, session: str) -> FastAPI:
    """Fake memlord implementing the OAuth + MCP surface."""
    app = FastAPI()
    code_value = "code-abc123"

    @app.get("/authorize")
    def authorize():
        return Response(status_code=302, headers={"Location": "/login?id=pending-1"})

    @app.get("/login")
    def login():
        resp = Response()
        resp.set_cookie("memlord_oauth_pending", "pending-1")
        return resp

    @app.get("/login/google-resume")
    def google_resume(request: Request):
        cookie = request.headers.get("cookie", "")
        recorder.session_resumes.append(cookie)
        if f"memlord_session={session}" not in cookie:
            return Response(status_code=401)
        return Response(
            status_code=302,
            headers={"Location": f"http://127.0.0.1:49152/cb?code={code_value}&state=carolina"},
        )

    @app.post("/login")
    async def login_post(request: Request):
        import urllib.parse

        raw = await request.body()
        form = urllib.parse.parse_qs(raw.decode())
        recorder.api_key_logins.append(form.get("api_key", [""])[0])
        return Response(
            status_code=302,
            headers={"Location": f"http://127.0.0.1:49152/cb?code={code_value}&state=carolina"},
        )

    @app.post("/token")
    async def token(request: Request):
        form = await request.form()
        assert form["grant_type"] == "authorization_code"
        assert form["code"] == code_value
        assert form["code_verifier"]
        return {"access_token": "jwt-test-token", "expires_in": 3600}

    @app.post("/mcp")
    async def mcp(request: Request):
        recorder.mcp_auth_headers.append(request.headers.get("authorization"))
        recorder.mcp_cookies.append(request.headers.get("cookie", ""))
        body = await request.json()
        if body.get("method") == "initialize":
            return Response(
                content='{"jsonrpc":"2.0","id":0,"result":{"protocolVersion":"2025-03-26"}}',
                media_type="application/json",
                headers={"mcp-session-id": "sess-1"},
            )
        if body.get("method") == "notifications/initialized":
            return Response(status_code=202)
        return Response(
            content=(
                '{"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text",'
                '"text":"[\\"ok\\"]"}]}}'
            ),
            media_type="application/json",
        )

    return app


def _member(session: str) -> MemberContext:
    return MemberContext(
        uid=9,
        display_name="Carolina",
        email="coach@example.com",
        role="owner",
        workspace_id=settings.CAROLINA_WORKSPACE_ID,
        personal_workspace_id=21,
        memlord_session=session,
    )


async def _make_clients(app: FastAPI):
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://memlord", follow_redirects=False), transport


@pytest.mark.asyncio
async def test_call_mcp_tool_sends_bearer_and_session_cookie(monkeypatch):
    session = "9:1700000000:deadbeef"
    recorder = _Recorder()
    upstream = _build_memlord(recorder, session)
    client, _ = await _make_clients(upstream)

    monkeypatch.setattr(settings, "MEMLORD_MCP_URL", "http://memlord/mcp")
    monkeypatch.setattr(mcp_oauth, "_auth_client", client)
    monkeypatch.setattr(memlord_client_module, "_http_client", client)
    mcp_oauth.reset_cache()

    result = await memlord_client_module.memlord_client.call_mcp_tool(
        "list_workspaces", {}, _member(session)
    )

    assert result["success"] is True
    # The MCP endpoint must see the OAuth-issued Bearer token...
    assert recorder.mcp_auth_headers
    assert all(h == "Bearer jwt-test-token" for h in recorder.mcp_auth_headers)
    # ...and the member session cookie alongside it.
    assert recorder.mcp_cookies
    assert all(f"memlord_session={session}" in c for c in recorder.mcp_cookies)
    # The member session authenticated the OAuth resume step (the pending
    # cookie rides along; the session cookie must be present).
    assert recorder.session_resumes
    assert all(
        f"memlord_session={session}" in c for c in recorder.session_resumes
    )


@pytest.mark.asyncio
async def test_call_mcp_tool_api_key_branch_without_ctx(monkeypatch):
    recorder = _Recorder()
    upstream = _build_memlord(recorder, session="unused")
    client, _ = await _make_clients(upstream)

    monkeypatch.setattr(settings, "MEMLORD_MCP_URL", "http://memlord/mcp")
    monkeypatch.setattr(settings, "MEMLORD_API_KEY", __import__("pydantic").SecretStr("mlk_service_key"))
    monkeypatch.setattr(mcp_oauth, "_auth_client", client)
    monkeypatch.setattr(memlord_client_module, "_http_client", client)
    mcp_oauth.reset_cache()

    result = await memlord_client_module.memlord_client.call_mcp_tool(
        "list_workspaces", {}, ctx=None
    )

    assert result["success"] is True
    # No member context: the service API key completed the login form.
    assert recorder.api_key_logins == ["mlk_service_key"]
    assert all(h == "Bearer jwt-test-token" for h in recorder.mcp_auth_headers)
    # No session cookie in the no-ctx branch.
    assert all("memlord_session" not in c for c in recorder.mcp_cookies)

"""Contract tests for the portal API surface: JSON body validation,
field whitelisting on memory updates, and upload limits."""

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from app.auth import MemberContext, get_member, get_member_api
from app.config import settings
from app.routers import portal
from app.services import memlord_client as memlord_client_module


def _member():
    return MemberContext(uid=7, display_name='Test', email='test@example.com', role='member',
                         workspace_id=settings.CAROLINA_WORKSPACE_ID, personal_workspace_id=21,
                         memlord_session='test-session')


@pytest.fixture
def dashboard(monkeypatch):
    app = FastAPI()
    app.include_router(portal.router)

    async def member():
        return _member()

    app.dependency_overrides[get_member] = member
    app.dependency_overrides[get_member_api] = member
    monkeypatch.setattr(settings, 'CAROLINA_MEMORY_WRITE_ENABLED', True)
    return app


@pytest.mark.asyncio
async def test_create_memory_rejects_malformed_json(dashboard, monkeypatch):
    upstream = FastAPI()

    @upstream.post('/api/memories/create')
    async def create(request: Request):
        return {'id': 1}

    async with AsyncClient(transport=ASGITransport(app=upstream), base_url='http://memlord') as backing:
        monkeypatch.setattr(portal, '_http_client', backing)
        async with AsyncClient(transport=ASGITransport(app=dashboard), base_url='http://dashboard') as client:
            resp = await client.post(
                '/api/memories/create',
                content=b'{"name": "broken",',
                headers={'Content-Type': 'application/json'},
            )
            assert resp.status_code == 422  # not a 500


@pytest.mark.asyncio
async def test_update_memory_whitelists_fields(dashboard, monkeypatch):
    upstream = FastAPI()
    received = {}

    @upstream.put('/api/memories/{ws_id}/{memory_id}')
    async def update(ws_id: int, memory_id: int, request: Request):
        received['body'] = await request.json()
        return {'ok': True}

    async with AsyncClient(transport=ASGITransport(app=upstream), base_url='http://memlord') as backing:
        monkeypatch.setattr(portal, '_http_client', backing)
        async with AsyncClient(transport=ASGITransport(app=dashboard), base_url='http://dashboard') as client:
            resp = await client.put(
                f'/api/memories/{settings.CAROLINA_WORKSPACE_ID}/5',
                json={'name': 'new-name', 'content': 'c', 'workspace_id': 999,
                      'owner': 'someone-else', 'metadata': {'k': 'v'}},
            )
            assert resp.status_code == 200
            # Only the updatable fields may reach Memlord.
            assert received['body'] == {
                'name': 'new-name', 'content': 'c', 'metadata': {'k': 'v'},
            }

            # Nothing updatable in the payload: 422, no upstream write.
            resp = await client.put(
                f'/api/memories/{settings.CAROLINA_WORKSPACE_ID}/5',
                json={'workspace_id': 999},
            )
            assert resp.status_code == 422
            assert received['body'] == {
                'name': 'new-name', 'content': 'c', 'metadata': {'k': 'v'},
            }

            # Workspace access check still applies.
            resp = await client.put(
                '/api/memories/999/5',
                json={'name': 'x'},
            )
            assert resp.status_code == 403


@pytest.mark.asyncio
async def test_attachment_upload_rejects_oversize_and_bad_type(dashboard, monkeypatch):
    upstream = FastAPI()
    uploaded = []

    @upstream.post('/api/attachments/memories/{memory_id}/attachments')
    async def upload(memory_id: int, request: Request):
        body = await request.body()
        uploaded.append(len(body))
        return {'id': 1}

    async def fake_detail(ctx, memory_id):
        return {'id': memory_id}

    monkeypatch.setattr(memlord_client_module.memlord_client, 'get_memory_detail', fake_detail)

    async with AsyncClient(transport=ASGITransport(app=upstream), base_url='http://memlord') as backing:
        monkeypatch.setattr(portal, '_http_client', backing)
        monkeypatch.setattr(settings, 'CAROLINA_MAX_UPLOAD_MB', 0)  # 0 bytes allowed
        async with AsyncClient(transport=ASGITransport(app=dashboard), base_url='http://dashboard') as client:
            # Oversize (any payload exceeds the 0-byte cap) -> 413, nothing proxied.
            resp = await client.post(
                '/api/attachments/memories/1/attachments',
                files={'file': ('a.pdf', b'x' * 10, 'application/pdf')},
            )
            assert resp.status_code == 413
            assert uploaded == []

            # Allowed size but disallowed content type -> 415.
            monkeypatch.setattr(settings, 'CAROLINA_MAX_UPLOAD_MB', 200)
            resp = await client.post(
                '/api/attachments/memories/1/attachments',
                files={'file': ('evil.exe', b'MZ...', 'application/x-msdownload')},
            )
            assert resp.status_code == 415
            assert uploaded == []


@pytest.mark.asyncio
async def test_tags_proxies_real_route(dashboard, monkeypatch):
    upstream = FastAPI()

    @upstream.get('/api/tags-manage/list')
    def tags():
        return {'tags': [
            {'name': 'recipes', 'workspace_id': settings.CAROLINA_WORKSPACE_ID, 'memory_count': 3},
            {'name': 'global', 'workspace_id': None, 'memory_count': 1},
            {'name': 'other-ws', 'workspace_id': 42, 'memory_count': 9},
        ]}

    async with AsyncClient(transport=ASGITransport(app=upstream), base_url='http://memlord') as backing:
        monkeypatch.setattr(portal, '_http_client', backing)
        monkeypatch.setattr(settings, 'MEMLORD_BASE_URL', 'http://memlord')
        async with AsyncClient(transport=ASGITransport(app=dashboard), base_url='http://dashboard') as client:
            resp = await client.get('/api/tags')
            assert resp.status_code == 200
            names = [t['name'] for t in resp.json()['tags']]
            # Carolina-workspace and global tags only.
            assert names == ['recipes', 'global']

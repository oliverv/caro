"""Exercise task creation against the deployed Memlord request contract."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from app.auth import MemberContext, get_member, get_member_api
from app.config import settings
from app.routers import portal


class UpstreamMemoryRequest(BaseModel):
    name: str
    content: str
    workspace_id: int
    memory_type: str
    tags: list[str]
    metadata: dict


@pytest.mark.asyncio
async def test_task_creation_preserves_workspace_and_task_metadata(monkeypatch):
    upstream = FastAPI()
    stored = []

    @upstream.post('/api/memories/create')
    async def create_memory(body: UpstreamMemoryRequest):
        item = {'id': len(stored) + 1, **body.model_dump()}
        stored.append(item)
        return item

    dashboard = FastAPI()
    dashboard.include_router(portal.router)

    async def member():
        return MemberContext(uid=7, display_name='Test', email='test@example.com', role='member',
                             workspace_id=settings.CAROLINA_WORKSPACE_ID, personal_workspace_id=21,
                             memlord_session='test-session')

    dashboard.dependency_overrides[get_member] = member
    dashboard.dependency_overrides[get_member_api] = member
    monkeypatch.setattr(settings, 'CAROLINA_MEMORY_WRITE_ENABLED', True)
    async with AsyncClient(transport=ASGITransport(app=upstream), base_url='http://memlord') as backing:
        monkeypatch.setattr(portal, '_http_client', backing)
        async with AsyncClient(transport=ASGITransport(app=dashboard), base_url='http://dashboard') as client:
            for workspace_id in (settings.CAROLINA_WORKSPACE_ID, 21):
                task = {'name': 'tarea-verify', 'content': 'Verify task creation',
                        'workspace_id': workspace_id, 'memory_type': 'instruction', 'tags': ['tarea'],
                        'metadata': {'task': True, 'task_title': 'Verify task creation', 'done': False, 'priority': 'med'}}
                response = await client.post('/api/memories/create', json=task)
                assert response.status_code == 200
                assert stored[-1]['workspace_id'] == workspace_id
                assert stored[-1]['name'] == task['name']
                assert stored[-1]['metadata'] == task['metadata']

            denied = await client.post('/api/memories/create', json={**task, 'workspace_id': 999})
            assert denied.status_code == 403
            assert len(stored) == 2

            monkeypatch.setattr(settings, 'CAROLINA_MEMORY_WRITE_ENABLED', False)
            readonly = await client.post('/api/memories/create', json=task)
            assert readonly.status_code == 403
            assert len(stored) == 2

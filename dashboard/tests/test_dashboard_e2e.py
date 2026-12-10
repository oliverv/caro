import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.fixture
def anyio_backend():
    return 'asyncio'

@pytest.mark.asyncio
async def test_health():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    
@pytest.mark.asyncio
async def test_dashboard_e2e_isolation():
    # We just want to make sure it loads and the modules router works
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Without auth
        response = await ac.get("/memory/carolina")
        assert response.status_code == 303
        assert response.headers["Location"] == "/memory/carolina/login"
        
        # Test content module API (mocking the get_member dependency)
        from app.auth import MemberContext
        from app.routers.portal import get_member
        
        async def mock_get_member():
            return MemberContext(
                uid=1,
                display_name="Oliver",
                email="oliver@example.com",
                role="admin",
                workspace_id=17,
                personal_workspace_id=2,
                memlord_session="test-session"
            )
            
        app.dependency_overrides[get_member] = mock_get_member
        
        # Test creating a task
        task_data = {
            "title": "Test Task",
            "status": "pending",
            "priority": "high",
            "category": "Operaciones"
        }
        response = await ac.post("/api/dashboard/tasks", json=task_data)
        assert response.status_code == 200
        
        # Check task was created
        response = await ac.get("/api/dashboard/tasks")
        assert response.status_code == 200
        data = response.json()
        assert len(data["items"]) >= 1
        assert data["items"][0]["title"] == "Test Task"
        
        app.dependency_overrides.clear()

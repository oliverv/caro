import csv
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth import MemberContext
from app.config import settings
from app.main import app
from app.routers.library import library_member
from app.services.library_catalog import db, index_archive


@pytest.mark.asyncio
async def test_private_catalog_and_idempotent_index(tmp_path, monkeypatch):
    root = tmp_path / "references"
    photos = root / "carolina-pictures"
    reels = root / "carolina-reels"
    photos.mkdir(parents=True)
    reels.mkdir()
    (root / "carolina-shorts").mkdir()
    (root / "carolina-youtube-videos").mkdir()
    (photos / "123_456_family.jpg").write_bytes(b"photo")
    with (photos / "carolina_metadata.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["SourceFile", "ImageWidth", "ImageHeight"])
        writer.writeheader()
        writer.writerow({"SourceFile": "123_456.jpg", "ImageWidth": 640, "ImageHeight": 480})
    with (photos / "carolina_analysis.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["filename", "description"])
        writer.writeheader()
        writer.writerow({"filename": "123_456.jpg", "description": "Private family scene"})
    (reels / "reel.mp4").write_bytes(b"video-data")
    (reels / "metadata.csv").write_text("file,duration_s,width,height,instagram_url\nreel.mp4,10,720,1280,https://www.instagram.com/reel/reel/\n")
    monkeypatch.setattr(settings, "CAROLINA_LIBRARY_ROOT", root)
    monkeypatch.setattr(settings, "CAROLINA_LIBRARY_DB", tmp_path / "catalog.db")
    assert index_archive() == index_archive() == 2
    assert db().execute("SELECT count(*) FROM assets").fetchone()[0] == 2
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/library/assets")).status_code == 401

        async def member():
            return MemberContext(uid=1, display_name="Test", email="test@example.com",
                                 role="owner", workspace_id=17, personal_workspace_id=None,
                                 memlord_session="test")

        app.dependency_overrides[library_member] = member
        try:
            result = await client.get("/api/library/assets", params={"q": "family"})
            assert result.status_code == 200 and result.json()["total"] == 1
            asset_id = result.json()["items"][0]["id"]
            result = await client.get(f"/api/library/assets/{asset_id}/preview")
            assert result.status_code == 200
            assert result.headers["cache-control"] == "private, no-store"
            assert "relative_path" not in (await client.get(f"/api/library/assets/{asset_id}")).json()
            created = await client.post("/api/library/collections", json={"name": "Ideas"})
            assert created.status_code == 201
            cid = created.json()["id"]
            assert (await client.post(f"/api/library/collections/{cid}/assets/{asset_id}")).status_code == 204
            assert len((await client.get(f"/api/library/collections/{cid}/assets")).json()["items"]) == 1
            assert (await client.post(f"/api/library/favorites/{asset_id}")).status_code == 204
            assert len((await client.get("/api/library/favorites")).json()["items"]) == 1
        finally:
            app.dependency_overrides.clear()

"""Regression tests: tag-based projects and Mira's memory search."""
import asyncio

import pytest

from app.routers import nuance
from app.routers.portal import _slugify
from app.services.local_store import LocalStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.local_store.settings.CAROLINA_DASHBOARD_DATA_DIR", tmp_path)
    return LocalStore()


def test_slugify_strips_accents_and_symbols():
    assert _slugify("Libro Keto DIOSA ñ!") == "libro-keto-diosa-n"
    assert _slugify("  ¿¿  ") == ""


def test_project_create_list_and_duplicate(store):
    item = store.create_project(17, "Libro Keto", "libro-keto", None, 1)
    assert item["tag"] == "project:libro-keto"
    assert store.create_project(17, "Libro keto", "libro-keto", None, 1) is None
    assert [p["name"] for p in store.list_projects(17)] == ["Libro Keto"]
    assert store.list_projects(99) == []


def test_search_memories_never_claims_empty_workspace(monkeypatch):
    calls = []

    async def fake_list(ctx, scope, page, page_size, q=None, **_):
        calls.append(q)
        if q is None:
            return {"items": [{"id": 1, "name": "launch-plan"}], "total": 27}
        return {"items": [], "total": 0}

    monkeypatch.setattr(nuance.memlord_client, "list_memories", fake_list)
    result = asyncio.run(nuance._search_memories("Dave from yesterday", member=None))
    assert result["matches"] == []
    assert "not empty" in result["note"] and "54" in result["note"]  # 27 per scope x2
    assert "launch-plan" in result["recent_titles"]
    assert "yesterday" in calls  # retried word by word


def test_search_memories_returns_trimmed_matches(monkeypatch):
    async def fake_list(ctx, scope, page, page_size, q=None, **_):
        return {"items": [{"id": 7, "name": "keto-price", "content": "x" * 900, "tags": ["keto"]}] if scope == "project" else [], "total": 1}

    monkeypatch.setattr(nuance.memlord_client, "list_memories", fake_list)
    result = asyncio.run(nuance._search_memories("keto", member=None))
    assert result["matches"][0]["title"] == "keto-price"
    assert len(result["matches"][0]["content"]) <= 601

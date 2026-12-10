"""Voice settings and authenticated relay regressions (no upstream requests)."""

import asyncio
import json
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from app.config import settings
from fastapi import FastAPI, HTTPException, WebSocketDisconnect
from fastapi.testclient import TestClient

from app.auth import MemberContext
from app.routers import voice


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(voice.router)
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize("language", ["es", "en"])
def test_language_default_and_memory_context(language):
    # Default voices are env-overridable (DEEPGRAM_VOICE_ES/EN), so compare to settings.
    model = settings.DEEPGRAM_VOICE_ES if language == "es" else settings.DEEPGRAM_VOICE_EN
    payload = voice.build_settings(language, "", "Memory: upcoming launch on Friday")
    assert payload["agent"]["speak"]["provider"]["model"] == model
    assert payload["agent"]["listen"]["provider"]["language_hints"] == [language]
    assert "Memory: upcoming launch on Friday" in payload["agent"]["think"]["prompt"]


@pytest.mark.parametrize("language,model", [
    ("en", "aura-2-celeste-en"),
    ("en", "aura-2-celeste-es"),
    ("es", "aura-2-apollo-es"),
    ("fr", ""),
    ("en", ["aura-2-thalia-en"]),
])
def test_rejects_unavailable_or_cross_language_voice(language, model):
    with pytest.raises(ValueError):
        voice.build_settings(language, model)


@pytest.mark.parametrize("cookie", [None, "invalid-session"])
@pytest.mark.parametrize("endpoint", ["/api/voice/ws", "/api/voice/dictation/ws"])
def test_shared_token_cannot_bypass_member_session(client, cookie, endpoint):
    if cookie:
        client.cookies.set("memlord_session", cookie)
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(endpoint + "?token=change-me"):
            pytest.fail("Unauthenticated connection was accepted")
    assert error.value.code == 1008


@pytest.mark.parametrize("endpoint", ["/api/voice/ws", "/api/voice/dictation/ws"])
def test_cross_origin_rejected_before_session_lookup(client, monkeypatch, endpoint):
    verify = AsyncMock()
    monkeypatch.setattr(voice, "verify_member_session", verify)
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(endpoint, headers={"origin": "https://attacker.example"}):
            pytest.fail("Cross-origin connection was accepted")
    assert error.value.code == 1008
    verify.assert_not_awaited()


@pytest.mark.parametrize("endpoint", ["/api/voice/ws", "/api/voice/dictation/ws"])
def test_expired_member_session_rejected(client, monkeypatch, endpoint):
    monkeypatch.setattr(voice, "verify_member_session", AsyncMock(side_effect=HTTPException(401)))
    client.cookies.set("memlord_session", "expired")
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(endpoint):
            pytest.fail("Expired session was accepted")
    assert error.value.code == 1008


def test_authenticated_relay_uses_members_memories_and_delivers_pcm(client, monkeypatch):
    member = MemberContext(uid=7, display_name="Test", email="test@example.com", role="member",
                           workspace_id=17, personal_workspace_id=21, memlord_session="valid")
    verify = AsyncMock(return_value=member)
    context = AsyncMock(return_value="Memory: upcoming launch on Friday")
    monkeypatch.setattr(voice, "verify_member_session", verify)
    monkeypatch.setattr(voice, "build_context_from_memories", context)
    monkeypatch.setattr(voice, "DEEPGRAM_API_KEY", "test-key")
    sent = []

    class Upstream:
        close_code = 1000
        close_reason = ""

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def send(self, payload):
            sent.append(json.loads(payload))

        def __aiter__(self):
            return self.frames()

        async def frames(self):
            yield json.dumps({"type": "SettingsApplied"})
            yield b"\x00\x01\x02\x03"

    monkeypatch.setattr(voice.websockets, "connect", lambda *args, **kwargs: Upstream())
    client.cookies.set("memlord_session", "valid")
    with client.websocket_connect("/api/voice/ws", headers={"origin": "http://testserver"}) as ws:
        ws.send_json({"type": "Start", "language": "en"})
        assert ws.receive_json() == {"type": "RelayStatus", "status": "connecting"}
        assert ws.receive_json() == {"type": "SettingsApplied"}
        assert ws.receive_bytes() == b"\x00\x01\x02\x03"
        assert ws.receive_json()["status"] == "closed"
    verify.assert_awaited_once_with("valid")
    context.assert_awaited_once_with(query="", ctx=member, limit=voice.settings.CAROLINA_LLM_CONTEXT_MEMORIES)
    assert sent[0]["agent"]["speak"]["provider"]["model"] == "aura-2-thalia-en"
    assert "Memory: upcoming launch on Friday" in sent[0]["agent"]["think"]["prompt"]


@pytest.mark.parametrize("start", [
    {"type": "Start", "language": "fr"},
    {"type": "Start", "language": ["es"]},
    {"type": "Start"},
    {"type": "Settings", "language": "es"},
    [],
])
def test_dictation_rejects_invalid_start_without_upstream(client, monkeypatch, start):
    member = MemberContext(uid=7, display_name="Test", email="test@example.com", role="member",
                           workspace_id=17, personal_workspace_id=21, memlord_session="valid")
    monkeypatch.setattr(voice, "verify_member_session", AsyncMock(return_value=member))
    connect = AsyncMock()
    monkeypatch.setattr(voice.websockets, "connect", connect)
    client.cookies.set("memlord_session", "valid")
    with client.websocket_connect("/api/voice/dictation/ws") as ws:
        ws.send_json(start)
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 1008
    connect.assert_not_called()


def test_dictation_missing_key_reports_real_unavailability(client, monkeypatch):
    member = MemberContext(uid=7, display_name="Test", email="test@example.com", role="member",
                           workspace_id=17, personal_workspace_id=21, memlord_session="valid")
    monkeypatch.setattr(voice, "verify_member_session", AsyncMock(return_value=member))
    monkeypatch.setattr(voice, "DEEPGRAM_API_KEY", None)
    client.cookies.set("memlord_session", "valid")
    with client.websocket_connect("/api/voice/dictation/ws") as ws:
        ws.send_json({"type": "Start", "language": "es"})
        assert ws.receive_json() == {"type": "RelayError", "message": "Dictation is not configured"}


@pytest.mark.parametrize("language", ["es", "en"])
def test_dictation_authenticated_pcm_and_final_flush(client, monkeypatch, language):
    member = MemberContext(uid=7, display_name="Test", email="test@example.com", role="member",
                           workspace_id=17, personal_workspace_id=21, memlord_session="valid")
    verify = AsyncMock(return_value=member)
    context = AsyncMock()
    monkeypatch.setattr(voice, "verify_member_session", verify)
    monkeypatch.setattr(voice, "build_context_from_memories", context)
    monkeypatch.setattr(voice, "DEEPGRAM_API_KEY", "server-only-test-key")
    sent, connection = [], {}

    class Upstream:
        async def __aenter__(self):
            self.frames = asyncio.Queue()
            await self.frames.put(json.dumps({"type": "Metadata", "request_id": "test"}))
            return self

        async def __aexit__(self, *args):
            pass

        async def send(self, payload):
            sent.append(payload)
            if isinstance(payload, bytes):
                await self.frames.put(json.dumps({
                    "type": "Results", "is_final": False, "start": 0, "duration": 1,
                    "channel": {"alternatives": [{"transcript": "Hello"}]},
                }))
            elif json.loads(payload)["type"] == "CloseStream":
                await self.frames.put(json.dumps({
                    "type": "Results", "is_final": True, "start": 0, "duration": 1,
                    "channel": {"alternatives": [{"transcript": "Hello world."}]},
                }))
                await self.frames.put(None)

        def __aiter__(self):
            return self.read_frames()

        async def read_frames(self):
            while True:
                frame = await self.frames.get()
                if frame is None:
                    return
                yield frame

    def connect(url, **kwargs):
        connection.update(url=url, **kwargs)
        return Upstream()

    monkeypatch.setattr(voice.websockets, "connect", connect)
    client.cookies.set("memlord_session", "valid")
    with client.websocket_connect("/api/voice/dictation/ws", headers={"origin": "http://testserver"}) as ws:
        ws.send_json({"type": "Start", "language": language, "sample_rate": 8000, "api_key": "client-ignored"})
        assert ws.receive_json() == {"type": "RelayStatus", "status": "ready"}
        assert ws.receive_json()["type"] == "Metadata"
        ws.send_json({"type": "Settings", "api_key": "must-not-forward"})
        ws.send_bytes(b"\x00\x01\x02\x03")
        assert ws.receive_json()["is_final"] is False
        ws.send_json({"type": "CloseStream"})
        final = ws.receive_json()
        assert final["is_final"] is True
        assert final["channel"]["alternatives"][0]["transcript"] == "Hello world."
        assert ws.receive_json() == {"type": "RelayStatus", "status": "closed"}
    verify.assert_awaited_once_with("valid")
    context.assert_not_awaited()
    query = parse_qs(urlsplit(connection["url"]).query)
    assert query["model"] == ["nova-3"]
    assert query["language"] == [language]
    assert query["encoding"] == ["linear16"]
    assert query["sample_rate"] == ["48000"]
    assert query["channels"] == ["1"]
    assert query["interim_results"] == ["true"]
    assert connection["additional_headers"] == {"Authorization": "Token server-only-test-key"}
    assert sent == [b"\x00\x01\x02\x03", json.dumps({"type": "CloseStream"})]


def test_voice_settings_ready_requires_actual_event_type():
    async def exercise():
        delivered = asyncio.Event()
        sent = []

        class Browser:
            calls = 0

            async def receive(self):
                await delivered.wait()
                self.calls += 1
                if self.calls == 1:
                    return {"type": "websocket.receive", "bytes": b"\x01\x00"}
                return {"type": "websocket.disconnect"}

            async def send_text(self, frame):
                delivered.set()

        class Upstream:
            close_code = 1000
            close_reason = ""

            async def send(self, frame):
                sent.append(frame)

            def __aiter__(self):
                return self.frames()

            async def frames(self):
                yield json.dumps({"type": "ConversationText", "content": "SettingsApplied"})
                await asyncio.Event().wait()

        assert await voice._pump(Browser(), Upstream()) == "browser left"
        assert sent == []

    asyncio.run(exercise())

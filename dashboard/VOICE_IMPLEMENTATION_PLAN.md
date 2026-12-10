# Carolina Dashboard — Deepgram Voice Intelligence Implementation Plan

**Document:** `VOICE_IMPLEMENTATION_PLAN.md`  
**Status:** Planning Phase (Phase 1 of 10)  
**Date:** 2026-12-09  
**Scope:** Complete voice AI integration for `/Users/oliververmeulen/caro/dashboard/`

---
## Current relay configuration (2026-12-10)

- Voice uses Deepgram Flux multilingual STT, hosted Think-Fast, and Aura-2 TTS; text chat independently uses `CAROLINA_LLM_*`.
- Spanish defaults to `aura-2-celeste-es`; English defaults to `aura-2-thalia-en`. Voice selection is restricted to the selected language's catalog.
- `/api/voice/ws` verifies the `memlord_session` and workspace membership before accepting. Browser origins must match the request host. The old shared `VOICE_AUTH_KEY` is no longer used or returned.
- Both assistant clients use the current interface language and receive binary PCM as ArrayBuffer.
- Voice receives a bounded snapshot of the authenticated member's recent project/personal memories at call start, not live memory search. The prompt states this limitation explicitly.
- `/api/voice/health` reports key presence, not upstream availability.
- These notes describe the implemented relay, not completion of the broader plan below.


## Executive Summary

Implement a production-quality voice intelligence layer inside Carolina Dashboard using Deepgram APIs and official starter references.

**Key deliverables:**

1. Real-time voice agent with Flux conversational recognition (Spanish/English)
2. Universal dictation across all authenticated text inputs
3. Persistent global AI sidebar accessible from every dashboard page
4. Secure Deepgram integration without exposing API keys to browser
5. Audio intelligence workspace for transcription and media analysis
6. Modern theme system (light/dark) with warm Carolina brand palette
7. Complete Spanish/English localization
8. Modernized login page

**Non-goals:**

- Modify Carolina Studio, Memlord or other external projects
- Clone Carolina's voice or create a competing AI personality
- Automatically submit private media to external services
- Expose unauthenticated LLM endpoints
- Use experimental/Early Access Deepgram models as production dependencies

---

## Architectural Overview

### Component Responsibilities

```
┌─────────────────────────────────────────────────────────────┐
│          Carolina Dashboard (FastAPI + Jinja2)             │
│                                                              │
│  ┌────────────────────────────────────────────────────┐   │
│  │ Authentication & Authorization (Memlord session)   │   │
│  └────────────────────────────────────────────────────┘   │
│                                                              │
│  ┌────────────────────────────────────────────────────┐   │
│  │      Global Frontend Shell (Vue 3 / Alpine JS)     │   │
│  │  - Theme Manager (Light/Dark)                      │   │
│  │  - Language Switcher (ES/EN)                       │   │
│  │  - Persistent Assistant Sidebar                    │   │
│  │  - Dictation Manager (global)                      │   │
│  │  - Page Context Bridge                             │   │
│  └────────────────────────────────────────────────────┘   │
│                                                              │
│  ┌────────────────────────────────────────────────────┐   │
│  │   Carolina AI Backend Services                      │   │
│  │  - Voice Agent Orchestrator                        │   │
│  │  - Audio Session Coordinator                       │   │
│  │  - Deepgram Service Adapters                       │   │
│  │  - LLM Gateway (existing, unchanged)               │   │
│  │  - Tool Authorization & Execution                  │   │
│  │  - Context Builder                                 │   │
│  └────────────────────────────────────────────────────┘   │
│                                                              │
└─────────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│   Memlord        │ │   Deepgram       │ │   Carolina AI    │
│   (Memory +      │ │   (Speech +      │ │   (Existing LLM  │
│    Knowledge)    │ │    Audio)        │ │    Gateway)      │
└──────────────────┘ └──────────────────┘ └──────────────────┘
```

### Data Flow: Voice Conversation

```
Microphone → Deepgram Flux STT
         ↓
  Interim Transcription (UI)
         ↓
Final Transcription → Carolina AI
         ↓
LLM Response + Tool Calls
         ↓
Execute Authorized Tools → Memlord / Library / Dashboard
         ↓
Tool Results → LLM Context
         ↓
Deepgram Aura TTS ← LLM Response
         ↓
Speaker
```

### Data Flow: Universal Dictation

```
Microphone → Deepgram Nova-3 Streaming STT
         ↓
Interim Recognition → Input Field Preview
         ↓
Final Recognition → Insert at Caret Position
         ↓
Release Microphone
```

---

## Phase Breakdown

### Phase 1: Audit & Planning ✅ IN PROGRESS

**Deliverables:**
- ✅ This document
- Codebase structure audit
- Authentication & session model analysis
- Existing LLM gateway inspection
- Current frontend architecture (server-rendered + Alpine/Vue)
- Memlord integration points
- Library/media reference system
- Deepgram API and SDK compatibility matrix

**Timeline:** 1-2 days

**Blockers:**
- Current dashboard has bugs (grafo, subir endpoints) — must fix first

---

### Phase 2: Foundation & Localization

**Scope:**
- Add i18n framework (e.g., Flask-Babel or similar for Jinja2)
- Create ES/EN translation files for all interface strings
- Implement global language switcher on login and authenticated shell
- Design and implement warm light theme (cream/gold palette)
- Design and implement dark theme (deep/warm tones)
- Build theme switcher persistent across sessions
- Modernize login page with Carolina branding
- Ensure responsive mobile layouts

**Files to create/modify:**
- `app/i18n/` (new directory)
- `app/i18n/es.json`, `app/i18n/en.json`
- `app/static/css/themes.css` (new, theme variables)
- `app/templates/login.html` (redesign)
- `app/templates/base.html` (global language + theme switcher)
- `app/routers/settings.py` (store user preferences)
- `app/services/localization.py` (i18n helpers)

**Timeline:** 3-5 days

**Dependencies:** None (can run in parallel)

---

### Phase 3: Global Assistant Architecture

**Scope:**
- Implement persistent `AssistantDrawer` component (Vue 3 or Preact)
- Design collapsible/docked/floating/fullscreen layouts
- Implement conversation state persistence (localStorage + server)
- Add page context bridge
- Integrate with existing authentication
- WebSocket proxy for secure Deepgram communication

**Files to create/modify:**
- `app/static/js/assistant-drawer.js` (new, frontend component)
- `app/static/css/assistant.css` (new, component styles)
- `app/routers/assistant_ws.py` (new, WebSocket proxy)
- `app/services/conversation.py` (new, state management)
- `app/templates/base.html` (add drawer mount point)

**Timeline:** 4-6 days

**Dependencies:** Phase 2 (localization framework)

---

### Phase 4: Deepgram Service Adapters & Audio Management

**Scope:**
- Implement `DeepgramVoiceAgentAdapter` (FastAPI service)
- Implement `DeepgramDictationAdapter`
- Implement `DeepgramTranscriptionAdapter`
- Secure credential handling (server-side only, never to browser)
- WebSocket proxying for secure client authentication
- Audio session coordinator (prevent microphone conflicts)
- Error handling and recovery

**Files to create/modify:**
- `app/services/deepgram/voice_agent.py` (new)
- `app/services/deepgram/dictation.py` (new)
- `app/services/deepgram/transcription.py` (new)
- `app/services/audio_session.py` (new, coordinator)
- `app/routers/deepgram_proxy.py` (new, authenticated endpoints)
- `app/config.py` (add Deepgram credentials config)

**Timeline:** 5-7 days

**Dependencies:** Phase 3 (architecture)

---

### Phase 5: Universal Dictation

**Scope:**
- Build `DictationManager` frontend component
- Inject microphone buttons into all eligible text inputs
- Support for `<input>`, `<textarea>`, contenteditable elements
- Real-time interim transcription preview
- Exact caret position insertion
- Undo/clear actions
- Keyboard shortcut (e.g., Ctrl+Shift+M for Spanish locale)
- Exclude sensitive fields (passwords, auth tokens, API keys)
- Mobile and desktop support

**Eligible fields (Phase 5):**
- Global search
- Carolina AI chat
- Memory title/description
- Notes
- Tasks
- Content titles/descriptions

**Files to create/modify:**
- `app/static/js/dictation-manager.js` (new)
- `app/static/css/dictation.css` (new)
- `app/templates/base.html` (inject manager)
- Input template partials (add dictation buttons)

**Timeline:** 4-5 days

**Dependencies:** Phase 4 (audio adapters)

---

### Phase 6: Real-Time Voice Agent

**Scope:**
- Integrate Deepgram Voice Agent API (Flux conversational)
- Implement turn-taking and interruption detection
- Streaming TTS (Deepgram Aura)
- Live transcription display
- Voice state visualization (listening, thinking, speaking, error)
- Microphone/speaker controls
- Language selection (ES/EN)
- Voice selection (from Deepgram Aura options)
- Session lifecycle management

**Files to create/modify:**
- `app/services/deepgram/voice_agent.py` (extend)
- `app/static/js/voice-agent.js` (new, frontend)
- `app/static/css/voice-interface.css` (new, animated orb + waveform)
- `app/routers/voice_agent.py` (new, WebSocket endpoints)
- `app/templates/assistant-drawer.html` (voice interface)

**Timeline:** 6-8 days

**Dependencies:** Phase 4 (service adapters), Phase 3 (drawer architecture)

---

### Phase 7: Page Context & Tool Integration

**Scope:**
- Implement page-aware context bridge
- Retrieve authorized Memlord memories
- Retrieve authorized library metadata and transcripts
- Retrieve authorized documents
- Display context as removable attachment chips
- Implement tool schemas for voice agent:
  - Memory search/retrieval
  - Library search
  - Document metadata
  - Create/save operations (with explicit review)
- Server-side tool allowlist and permission checks
- Audit logging for tool usage

**Files to create/modify:**
- `app/services/context_bridge.py` (new)
- `app/services/tool_registry.py` (new)
- `app/routers/context_tools.py` (new, authorized operations)
- `app/services/deepgram/voice_agent.py` (add tool calling)
- `app/templates/assistant-drawer.html` (context chips)

**Timeline:** 5-7 days

**Dependencies:** Phase 6 (voice agent)

---

### Phase 8: Audio Intelligence Workspace

**Scope:**
- Add Transcription section in Biblioteca
- Support authorized audio/video uploads
- Deepgram prerecorded transcription
- Speaker diarization (where supported)
- Word-level timestamps
- Topic/sentiment analysis
- Transcript editing and export (TXT, JSON, SRT, WebVTT)
- Reuse existing Reel transcripts (avoid re-transcription)
- Cost controls before large jobs
- Distinguish Deepgram native analysis from LLM-based analysis

**Files to create/modify:**
- `app/routers/audio_intelligence.py` (new)
- `app/services/deepgram/transcription.py` (extend)
- `app/templates/carolina/audio-intelligence.html` (new)
- `app/static/js/audio-intelligence.js` (new)
- Extend `biblioteca.html` with Transcription tab

**Timeline:** 5-7 days

**Dependencies:** Phase 4 (transcription adapter)

---

### Phase 9: Settings, Diagnostics & Polish

**Scope:**
- Deepgram configuration section in Settings
- Integration status checks
- Connection diagnostics
- Voice selection UI
- Language preferences
- Audio input device selection
- Usage metrics and quotas
- Transcription job history
- Error logs
- Frontend polish (animations, accessibility, responsive)
- Keyboard navigation
- Screen reader support

**Files to create/modify:**
- `app/routers/settings.py` (extend)
- `app/templates/carolina/settings.html` (new Deepgram section)
- `app/static/js/diagnostics.js` (new)
- All frontend components (accessibility review)

**Timeline:** 4-6 days

**Dependencies:** Phase 6-8 (all core features)

---

### Phase 10: Integration Testing & Deployment

**Scope:**
- End-to-end browser testing (Chrome, Firefox, Safari, mobile)
- WebSocket behavior through Cloudflare (live environment)
- Conversation persistence across navigation
- Audio session cleanup on tab close / page navigation
- Microphone permission handling
- Language switching across app
- Theme persistence
- Authentication security review
- No permanent API keys in browser
- Deepgram rate limits and error recovery
- Memlord authorization enforcement
- Tool execution audit trail

**Testing Matrix:**
| Component | Desktop | Mobile | Dark | Light | ES | EN |
|-----------|---------|--------|------|-------|----|----|
| Login | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Voice Agent | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Dictation | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Library | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Transcription | ✓ | - | ✓ | ✓ | ✓ | ✓ |

**Deliverables:**
- `VOICE_TEST_RESULTS.md` (actual screenshots + verified flows)
- `IMPLEMENTATION_STATUS.md` (blockers, limitations, next steps)

**Timeline:** 4-7 days

**Dependencies:** Phases 2-9

---

## Total Estimated Timeline

| Phase | Effort | Cumulative |
|-------|--------|-----------|
| 1. Audit | 1-2 days | 1-2 days |
| 2. Foundation | 3-5 days | 4-7 days |
| 3. Architecture | 4-6 days | 8-13 days |
| 4. Adapters | 5-7 days | 13-20 days |
| 5. Dictation | 4-5 days | 17-25 days |
| 6. Voice Agent | 6-8 days | 23-33 days |
| 7. Tools & Context | 5-7 days | 28-40 days |
| 8. Audio Intelligence | 5-7 days | 33-47 days |
| 9. Settings & Polish | 4-6 days | 37-53 days |
| 10. Testing & Deployment | 4-7 days | 41-60 days |

**Realistic delivery: 2-3 months** (accounting for iteration, fixes, testing)

---

## Known Constraints & Decisions

### Authentication Model
- Use existing Memlord session cookies
- Server-side Deepgram credential handling only
- No permanent API keys in browser
- WebSocket proxy for authenticated streaming
- Short-lived scoped tokens where needed

### Language Support
- Deepgram Flux: Spanish and English conversational recognition
- Deepgram Nova-3: Multilingual streaming
- Application UI: ES/EN localization
- Note: Spoken punctuation commands may not be equally supported in both languages

### Audio Intelligence Limitations
- Some Deepgram features are model/language-specific
- Spanish analysis may require fallback to LLM-based processing
- Clearly distinguish native Deepgram features from AI-enhanced analysis
- Do not automatically submit private recordings

### Existing Architecture Preservation
- Keep LLM gateway unchanged
- Do not modify Memlord or Carolina Studio
- Maintain existing authorization model
- Reuse existing template engine and frontend framework
- Do not introduce unnecessary new frameworks

---

## Key Design Principles

1. **One Intelligence System:** Voice and text share the same Carolina AI, context, tools, and memory
2. **Security First:** Credentials server-side only; authenticated backend proxies for all sensitive operations
3. **Privacy Conscious:** Explicit user control over what media/data is sent to Deepgram or other external services
4. **Graceful Degradation:** Features fail safely without leaving orphaned sessions or microphone access
5. **Accessibility:** Full keyboard navigation, screen reader support, mobile-responsive
6. **Performance:** Efficient audio streaming, bounded queues, cleanup on navigation
7. **Transparency:** Clear indication of listening/thinking/speaking states; no simulated activity

---

## Success Criteria

- ✓ Voice conversation works in Spanish and English
- ✓ Dictation available throughout application
- ✓ Assistant accessible from every authenticated page
- ✓ Conversation persists across page navigation
- ✓ Page context automatically offered to AI
- ✓ Tools execute securely with authorization checks
- ✓ Memories and media can be referenced in voice conversation
- ✓ Audio sessions release resources correctly
- ✓ Theme and language preferences persist
- ✓ Login is modern and responsive
- ✓ No permanent API keys reach the browser
- ✓ Existing dashboard functionality intact

---

## Open Questions for Discovery (Phase 1)

1. **Deepgram Models:** Which Flux/Nova/Aura models are currently available in the Deepgram account?
2. **LLM Gateway:** Can existing Carolina AI LLM endpoint be safely exposed to voice agent, or does it need local proxy?
3. **Memlord Graph:** Does Memlord expose `/api/graph` endpoint, or should graph building happen locally?
4. **Deployment:** Will WebSocket connections through Cloudflare work without additional configuration?
5. **Performance:** Audio streaming through authenticated proxy — expected latency?
6. **Storage:** Where should conversation history persist — Memlord or local dashboard database?
7. **Billing:** Deepgram usage tracking — integrate with dashboard usage reporting or separate?

---

## Next Steps

1. ✅ Complete Phase 1 codebase audit
2. ✓ Confirm Deepgram API access and available models
3. Answer open questions above
4. Begin Phase 2 (foundation & localization) or start Phase 4 (service adapters) in parallel
5. Establish continuous deployment for browser testing through live Cloudflare route

---

**Document Status:** Ready for review and approval  
**Last Updated:** 2026-12-09  
**Owner:** Carolina Dashboard Implementation Team

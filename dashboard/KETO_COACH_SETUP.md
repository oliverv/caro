# Keto Coach DIOSA - Setup Guide

## Overview

The Keto Coach DIOSA is a specialized AI agent integrated into the Carolina Dashboard. It provides ketogenic nutrition coaching following Carolina Barcellona's DIOSA Method (Adaptación, Reparación, Optimización) for women 40+.

## What Was Created

### Backend (`app/routers/keto_coach.py`)
- **Endpoints:**
  - `GET /api/keto-coach/greeting` - Returns initial welcome message
  - `POST /api/keto-coach/chat` - Streaming chat endpoint with phase detection
  
- **Features:**
  - Full DIOSA Method system prompt embedded (3 phases: Regular, Reparar, Optimizar)
  - Phase detection from user messages
  - Integration with existing LLM service (`app.services.llm_provider.create_llm_provider`)
  - Automatic conversation persistence to Memlord
  - Docker-compatible (uses existing service URLs from env vars)

- **Phase Detection:**
  - Analyzes user messages for phase keywords
  - Returns phase badge in response (Regular, Reparar, Optimizar)
  - Tags memories with detected phase

### Frontend (`frontend/src/pages/KetoCoach.tsx`)
- **Features:**
  - React/TypeScript chat interface with purple/pink/orange gradient theme
  - Loads greeting message on mount
  - Real-time streaming responses with SSE
  - Phase badge display (color-coded per phase)
  - Typing indicators and auto-scroll
  - Mobile-responsive design
  - Markdown-like formatting support (bold text, line breaks)

- **Design:**
  - Heart icon header with gradient
  - Clean message bubbles
  - User messages: purple-to-pink gradient
  - System/greeting: orange-to-pink gradient
  - Assistant messages: white with purple border
  - Phase badges: green (Regular), orange (Reparar), purple (Optimizar)

### Backend Registration
- Updated `app/main.py` to import and include the keto_coach router
- Router automatically registered at `/api/keto-coach` prefix

## Manual Steps Required

**⚠️ IMPORTANT: You must complete these steps for the Keto Coach to be accessible in the UI:**

### 1. Add Route to App.tsx

Open `frontend/src/App.tsx` and add:

```tsx
import KetoCoach from './pages/KetoCoach';

// Inside your Routes component:
<Route path="/keto-coach" element={<KetoCoach />} />
```

### 2. Add Sidebar Menu Item

Open your sidebar component (likely `frontend/src/components/Sidebar.tsx` or similar) and add:

```tsx
import { Heart } from 'lucide-react';

// Add this menu item:
{
  name: 'Coach Keto',
  path: '/keto-coach',
  icon: Heart
}
```

### 3. Rebuild and Deploy

Run the deployment script to rebuild the Docker image:

```bash
./deploy.sh
```

Or manually rebuild:

```bash
docker compose build
docker compose up -d
```

## Docker Networking

The Keto Coach router is Docker-compatible and uses the existing service configuration:

- **LLM Service:** Uses `app.services.llm_provider.create_llm_provider()` which respects env vars:
  - `CAROLINA_LLM_PROVIDER` (openai, anthropic, gemini, ollama)
  - `CAROLINA_LLM_API_BASE` (for local/custom endpoints)
  - `CAROLINA_LLM_API_KEY`
  - `CAROLINA_LLM_MODEL`

- **Memlord Integration:** Uses existing `app.services.memlord_client` with:
  - `MEMLORD_BASE_URL` (should be accessible from Docker container)
  - Session cookie passed through authentication

- **Authentication:** Uses existing `get_member_api` dependency (requires valid memlord_session cookie)

## Testing

### Backend Testing

```bash
# Check greeting endpoint
curl -X GET http://localhost:8000/api/keto-coach/greeting \
  -H "Cookie: memlord_session=YOUR_SESSION_COOKIE"

# Test chat endpoint
curl -X POST http://localhost:8000/api/keto-coach/chat \
  -H "Content-Type: application/json" \
  -H "Cookie: memlord_session=YOUR_SESSION_COOKIE" \
  -d '{"message": "Hola, tengo 45 años y quiero empezar con keto"}'
```

### Frontend Testing

1. Navigate to `/keto-coach` in your browser (after completing manual steps above)
2. Verify greeting message loads
3. Send a test message
4. Check for phase detection (try mentioning "fase regular" or "adaptación")
5. Verify messages are stored in Memlord (check `/memory/carolina`)

## System Prompt Summary

The Keto Coach DIOSA:
- Specializes in ketogenic nutrition for women 40+
- Follows Carolina Barcellona's DIOSA Method (3 phases)
- Always asks about age, phase, sleep, stress, energy before giving plans
- Never provides medical prescriptions or diagnoses
- Spanish by default, English if user writes in English
- Integrates holistic elements (4-7-8 breathing, restorative yoga)
- Professional, empowering tone without guilt

## Phase Breakdown

1. **REGULAR (Weeks 1-4)** - Adaptation
   - Smooth transition to ketosis
   - Focus: healthy fats, moderate plant protein, low-carb vegetables

2. **REPARAR (Months 2-3)** - Repair
   - Deepening ketosis
   - Focus: hormonal optimization, inflammation reduction

3. **OPTIMIZAR (Months 3+)** - Optimization
   - Sustainable maintenance
   - Focus: metabolic flexibility, strategic cycling

## Troubleshooting

### "Failed to load greeting"
- Check that backend is running: `docker ps`
- Verify memlord_session cookie is valid
- Check backend logs: `docker logs carolina-dashboard-backend`

### "No response from chat endpoint"
- Verify LLM service is configured: check `.env` for `CAROLINA_LLM_*` variables
- Test LLM endpoint independently
- Check Docker networking: ensure LLM service is accessible from container

### "Phase not detected"
- Phase detection is best-effort based on keywords
- Not all messages will trigger phase detection (by design)
- Phase is stored in conversation metadata

### Docker networking issues
- Ensure `CAROLINA_LLM_API_BASE` uses container-accessible hostname
  - ✅ Good: `http://host.docker.internal:11434/v1` (for local Ollama)
  - ✅ Good: `https://api.openai.com/v1`
  - ❌ Bad: `http://localhost:11434/v1` (from inside container)

## Files Created/Modified

### Created:
- `app/routers/keto_coach.py` - Backend router
- `frontend/src/pages/KetoCoach.tsx` - Frontend component
- `KETO_COACH_SETUP.md` - This file

### Modified:
- `app/main.py` - Added keto_coach router import and registration

### Still Required (Manual):
- `frontend/src/App.tsx` - Add route
- Sidebar component - Add menu item

## Memory Storage

Conversations are stored in Memlord with:
- **Memory Type:** `keto_coaching_session`
- **Tags:** `keto_coach`, `diosa`, `nutrition`, `phase_[regular|reparar|optimizar]`
- **Workspace:** Uses `CAROLINA_WORKSPACE_NAME` from env
- **Metadata:** Includes conversation_id, phase, model, usage stats

## Security Notes

- All endpoints require authentication via `get_member_api` dependency
- Uses existing session management (memlord_session cookie)
- No new authentication mechanisms introduced
- Respects existing CAROLINA_MEMORY_WRITE_ENABLED setting for persistence

## Future Enhancements

Potential improvements not included in initial implementation:
- Multi-turn conversation history (currently single-turn)
- Meal plan templates per phase
- Shopping list generation
- Progress tracking dashboard
- Integration with Carolina's media library for recipes
- Voice interface integration
- Push notifications for reminders

---

**Need help?** Check the main Carolina Dashboard documentation or contact the development team.

# Carolina Biblioteca local test results — 2026-12-09

- Indexed 1,461 media files in a temporary SQLite database: 1,268 photos, 153 Reels, 28 Shorts, 12 YouTube videos.
- Reindexed the same archive with no duplicate assets.
- Matched dimensions and descriptions to all 1,268 photos; linked 140 nonempty Reel transcripts.
- ASGI checks passed: unauthenticated catalog request rejected with 401; authenticated pagination and search returned results; private photo response used `Cache-Control: private, no-store`; video Range `bytes=0-99` returned HTTP 206 and 100 bytes.
- Existing and new dashboard test suite: 3 passed. Biblioteca JavaScript passed `node --check`; Python modules passed `compileall`.
- `docker compose config -q` and `docker compose build carolina-dashboard` succeeded. An isolated container indexed all 1,461 files through the read-only mount and generated a cached thumbnail.
- The running dashboard was observed as `unhealthy` because its old health check invokes `curl`, which is absent from that running image. The local Compose health check now uses Python's standard library. The running service was not restarted by this work.

These are local checks using a temporary database and a mocked member session. A real login, browser rendering, Cloudflare video seeking, thumbnail performance across the archive, and release of this local build remain unverified. No production service was restarted by this work and no original media was modified.

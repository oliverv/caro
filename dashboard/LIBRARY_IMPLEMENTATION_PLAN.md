# Carolina Biblioteca implementation plan

## Baseline and boundary

The dashboard already has a Biblioteca page for six brand assets and Memlord attachments. The working tree contained unrelated uncommitted changes before this work. A prelibrary snapshot of `app`, `docker-compose.yml`, `pyproject.toml`, and `tests` is at `/private/tmp/carolina-dashboard-prelibrary-20261209.tgz` (SHA-256 `d5e6f8019c37e0e440f071037721bfddd13d579f66b248e3ea803ef265b065db`). It is a local recovery aid, not a backup of the reference archive or data.

## Implemented local slice

The archive is mounted read only at `/app/references`. A separate SQLite catalog in `/app/data/carolina_library.db` holds metadata and FTS5 search. On startup, indexing runs only if the archive mount exists; failure is logged and does not stop the rest of the dashboard. Original media is not changed. The new `/api/library` router enforces the existing Carolina workspace session. The existing brand and Memlord sections remain in Biblioteca.

## Remaining work before deployment

1. Verify the actual container can write the catalog, and inspect its first index run and counts.
2. Confirm the intended authorized members; current access follows Carolina workspace membership, not a two-person allowlist.
3. Verify FFmpeg thumbnail generation in the actual container. Local code now caches small photo thumbnails and Reel posters; YouTube thumbnails are reused.
4. Add collection browsing, favorite filtering and commercial approval management. Collection creation and add-to-collection are present, as are personal favorite endpoints.
5. Add a reviewed library-search interface to Carolina AI. No archive material is sent to the configured LLM by this slice.
6. Add metadata diagnostics for conflicts, missing files, duplicate content and incomplete downloads; include cross-source snapshots without overwriting original records.
7. Test a real authenticated session and browser layout, plus video seeking through the public Cloudflare route. Do not restart or deploy without an explicit release decision.

## Rollback

Revert only the library-specific changes in `app/main.py`, `app/config.py`, `docker-compose.yml`, and `app/templates/carolina/biblioteca.html`, and remove `app/routers/library.py` and `app/services/library_catalog.py`. Do not reset the whole working tree. Preserve the existing `data` volume and reference archive.

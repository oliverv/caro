"""Authenticated media catalog and byte-range delivery."""

import sqlite3
import subprocess
import uuid
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from app.auth import MemberContext, verify_member_session
from app.services.library_catalog import db, index_archive, asset_path
from app.config import settings

router = APIRouter(prefix="/api/library", tags=["library"])


async def library_member(memlord_session: str | None = Cookie(None)) -> MemberContext:
    if not memlord_session:
        raise HTTPException(401, "Authentication required")
    return await verify_member_session(memlord_session)


def _get(asset_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM assets WHERE id=? AND missing=0", (asset_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Media not found")
        return dict(row)


@router.get("/stats")
def stats(member: MemberContext = Depends(library_member)):
    with db() as conn:
        rows = conn.execute("SELECT category, count(*) AS count FROM assets WHERE missing=0 GROUP BY category").fetchall()
    return {"counts": {row["category"]: row["count"] for row in rows}}


@router.get("/assets")
def assets(category: str | None = None, q: str | None = None, favorites: bool = False,
           page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=100),
           member: MemberContext = Depends(library_member)):
    where, params = ["a.missing=0"], []
    if favorites:
        where.append("a.id IN (SELECT asset_id FROM favorites WHERE user_id=?)")
        params.append(member.uid)
    if category:
        if category not in {"photos", "reels", "shorts", "youtube"}:
            raise HTTPException(400, "Invalid category")
        where.append("a.category=?")
        params.append(category)
    if q:
        where.append("a.id IN (SELECT id FROM assets_fts WHERE assets_fts MATCH ?)")
        phrase = '"' + q.strip().replace('"', '""') + '"'
        params.append(phrase)
    clause = " AND ".join(where)
    try:
        with db() as conn:
            total = conn.execute(f"SELECT count(*) FROM assets a WHERE {clause}", params).fetchone()[0]
            rows = conn.execute(f"""SELECT a.id,a.category,a.title,a.description,a.width,a.height,
                a.duration,a.size_bytes,a.source_url,a.metadata_source,a.commercial_approved,
                EXISTS(SELECT 1 FROM favorites f WHERE f.user_id=? AND f.asset_id=a.id) AS favorite
                FROM assets a WHERE {clause} ORDER BY a.category,a.relative_path LIMIT ? OFFSET ?""",
                [member.uid, *params, page_size, (page - 1) * page_size]).fetchall()
        return {"items": [dict(row) for row in rows], "total": total, "page": page}
    except sqlite3.OperationalError:
        raise HTTPException(400, "Invalid search")


@router.get("/assets/{asset_id}")
def asset(asset_id: str, member: MemberContext = Depends(library_member)):
    row = _get(asset_id)
    with db() as conn:
        favorite = conn.execute("SELECT 1 FROM favorites WHERE user_id=? AND asset_id=?",
                                (member.uid, asset_id)).fetchone()
    return {key: row[key] for key in (
        "id", "category", "title", "description", "transcript", "source_url",
        "width", "height", "duration", "size_bytes", "metadata_source",
        "visibility", "commercial_approved"
    )} | {"favorite": favorite is not None}


class AssetPatch(BaseModel):
    description: str | None = None


@router.patch("/assets/{asset_id}")
def patch_asset(asset_id: str, body: AssetPatch, member: MemberContext = Depends(library_member)):
    _get(asset_id)  # 404 if missing
    if body.description is not None:
        with db() as conn:
            conn.execute("UPDATE assets SET description=? WHERE id=?",
                         (body.description.strip(), asset_id))
    return {"ok": True}


@router.get("/assets/{asset_id}/transcript")
def transcript(asset_id: str, member: MemberContext = Depends(library_member)):
    row = _get(asset_id)
    return {"id": asset_id, "transcript": row["transcript"]}


@router.get("/assets/{asset_id}/preview")
def preview(asset_id: str, member: MemberContext = Depends(library_member)):
    row = _get(asset_id)
    if row["category"] != "photos":
        raise HTTPException(400, "Not an image")
    try:
        path = asset_path(row)
    except FileNotFoundError:
        raise HTTPException(404, "Media missing")
    return FileResponse(path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/assets/{asset_id}/thumbnail")
def thumbnail(asset_id: str, member: MemberContext = Depends(library_member)):
    row = _get(asset_id)
    try:
        path = asset_path(row)
    except FileNotFoundError:
        raise HTTPException(404, "Media missing")
    if row["category"] in {"shorts", "youtube"}:
        source_thumb = path.with_suffix(".webp")
        if source_thumb.is_file() and not source_thumb.is_symlink():
            return FileResponse(source_thumb, media_type="image/webp",
                                headers={"Cache-Control": "private, no-store"})
    cache = settings.CAROLINA_LIBRARY_DB.parent / "library-cache"
    cache.mkdir(parents=True, exist_ok=True)
    output = cache / f"{asset_id}.jpg"
    if not output.is_file() or output.stat().st_mtime_ns < row["mtime_ns"]:
        temporary = cache / f"{asset_id}.{uuid.uuid4().hex}.tmp"
        command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"]
        if row["category"] != "photos":
            command += ["-ss", "1"]
        command += ["-i", str(path), "-frames:v", "1", "-vf", "scale=320:-1",
                    "-f", "image2", "-vcodec", "mjpeg", "-y", str(temporary)]
        try:
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15)
            temporary.replace(output)
        except (OSError, subprocess.SubprocessError):
            temporary.unlink(missing_ok=True)
            raise HTTPException(503, "Thumbnail unavailable")
    return FileResponse(output, media_type="image/jpeg",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/assets/{asset_id}/stream")
def stream(asset_id: str, member: MemberContext = Depends(library_member)):
    row = _get(asset_id)
    if row["category"] == "photos":
        raise HTTPException(400, "Not a video")
    try:
        path = asset_path(row)
    except FileNotFoundError:
        raise HTTPException(404, "Media missing")
    return FileResponse(path, media_type="video/mp4",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/reindex")
def reindex(member: MemberContext = Depends(library_member)):
    if member.role != "owner":
        raise HTTPException(403, "Owner access required")
    return {"indexed": index_archive()}


class CollectionInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.get("/collections")
def collections(member: MemberContext = Depends(library_member)):
    with db() as conn:
        rows = conn.execute("""SELECT c.id,c.name,count(i.asset_id) AS count FROM collections c
            LEFT JOIN collection_items i ON i.collection_id=c.id GROUP BY c.id ORDER BY c.name""").fetchall()
    return {"items": [dict(row) for row in rows]}


@router.post("/collections", status_code=201)
def create_collection(body: CollectionInput, member: MemberContext = Depends(library_member)):
    try:
        with db() as conn:
            cursor = conn.execute("INSERT INTO collections(name) VALUES (?)", (body.name.strip(),))
            return {"id": cursor.lastrowid, "name": body.name.strip()}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Collection already exists")


@router.get("/collections/{collection_id}/assets")
def collection_assets(collection_id: int, member: MemberContext = Depends(library_member)):
    with db() as conn:
        rows = conn.execute("""SELECT a.id,a.category,a.title FROM assets a
            JOIN collection_items i ON i.asset_id=a.id WHERE i.collection_id=? AND a.missing=0
            ORDER BY a.title""", (collection_id,)).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.post("/collections/{collection_id}/assets/{asset_id}", status_code=204)
def add_to_collection(collection_id: int, asset_id: str,
                      member: MemberContext = Depends(library_member)):
    _get(asset_id)
    with db() as conn:
        if not conn.execute("SELECT 1 FROM collections WHERE id=?", (collection_id,)).fetchone():
            raise HTTPException(404, "Collection not found")
        conn.execute("INSERT OR IGNORE INTO collection_items VALUES (?,?)", (collection_id, asset_id))


@router.delete("/collections/{collection_id}/assets/{asset_id}", status_code=204)
def remove_from_collection(collection_id: int, asset_id: str,
                           member: MemberContext = Depends(library_member)):
    with db() as conn:
        conn.execute("DELETE FROM collection_items WHERE collection_id=? AND asset_id=?",
                     (collection_id, asset_id))


@router.get("/favorites")
def favorites(member: MemberContext = Depends(library_member)):
    with db() as conn:
        rows = conn.execute("""SELECT a.id,a.category,a.title FROM assets a
            JOIN favorites f ON f.asset_id=a.id WHERE f.user_id=? AND a.missing=0
            ORDER BY a.title""", (member.uid,)).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.post("/favorites/{asset_id}", status_code=204)
def add_favorite(asset_id: str, member: MemberContext = Depends(library_member)):
    _get(asset_id)
    with db() as conn:
        conn.execute("INSERT OR IGNORE INTO favorites VALUES (?,?)", (member.uid, asset_id))


@router.delete("/favorites/{asset_id}", status_code=204)
def remove_favorite(asset_id: str, member: MemberContext = Depends(library_member)):
    with db() as conn:
        conn.execute("DELETE FROM favorites WHERE user_id=? AND asset_id=?", (member.uid, asset_id))

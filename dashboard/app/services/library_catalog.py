"""Private, local Carolina media catalog. Originals are never modified."""

import csv
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from app.config import settings

CATEGORIES = {
    "photos": ("carolina-pictures", {".jpg", ".jpeg", ".png", ".webp"}),
    "reels": ("carolina-reels", {".mp4"}),
    "shorts": ("carolina-shorts", {".mp4"}),
    "youtube": ("carolina-youtube-videos", {".mp4"}),
}


def db():
    path = settings.CAROLINA_LIBRARY_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS assets (
            id TEXT PRIMARY KEY, category TEXT NOT NULL, relative_path TEXT NOT NULL UNIQUE,
            title TEXT, description TEXT, transcript TEXT, source_url TEXT,
            width INTEGER, height INTEGER, duration REAL, size_bytes INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL, metadata_source TEXT, visibility TEXT NOT NULL DEFAULT 'private',
            commercial_approved INTEGER NOT NULL DEFAULT 0, missing INTEGER NOT NULL DEFAULT 0
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS assets_fts USING fts5(id UNINDEXED, title, description, transcript);
        CREATE TABLE IF NOT EXISTS collections (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
        CREATE TABLE IF NOT EXISTS collection_items (
            collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
            asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            PRIMARY KEY(collection_id, asset_id)
        );
        CREATE TABLE IF NOT EXISTS favorites (
            user_id INTEGER NOT NULL, asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            PRIMARY KEY(user_id, asset_id)
        );
    """)
    return conn


def _csv_index(path, field):
    if not path.is_file():
        return {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return {row[field]: row for row in csv.DictReader(handle) if row.get(field)}


def _photo_key(name):
    # Carousel children have two numeric IDs. Never collapse them to their post ID.
    match = re.match(r"^(\d+)(?:_(\d+))?", name)
    return "_".join(x for x in match.groups() if x) + Path(name).suffix.lower() if match else name


def _metadata(root, category, path, photos, analysis, reels):
    stem = path.stem
    if category == "photos":
        key = _photo_key(path.name)
        item = photos.get(key, {})
        desc = analysis.get(key, {}).get("description")
        return (path.stem.split("_", 2)[-1].replace("-", " "), desc, None,
                int(item.get("ImageWidth") or 0), int(item.get("ImageHeight") or 0), None,
                ",".join(x for x in ("carolina_metadata.csv" if item else None,
                                      "carolina_analysis.csv" if desc else None) if x))
    if category == "reels":
        item = reels.get(path.name, {})
        transcript_path = root / "carolina-reels" / "transcripts" / (stem + ".txt")
        transcript = transcript_path.read_text(encoding="utf-8", errors="replace") if transcript_path.is_file() else None
        return (stem, None, transcript or None, int(item.get("width") or 0),
                int(item.get("height") or 0), float(item.get("duration_s") or 0),
                "carolina-reels/metadata.csv" if item else None)
    info_path = path.with_suffix(".info.json")
    item = json.loads(info_path.read_text(encoding="utf-8")) if info_path.is_file() else {}
    return (item.get("title") or stem, item.get("description"), None,
            int(item.get("width") or 0), int(item.get("height") or 0),
            float(item.get("duration") or 0), info_path.name if item else None)


def index_archive():
    root = settings.CAROLINA_LIBRARY_ROOT.resolve(strict=True)
    photos = _csv_index(root / "carolina-pictures" / "carolina_metadata.csv", "SourceFile")
    analysis = _csv_index(root / "carolina-pictures" / "carolina_analysis.csv", "filename")
    reels = _csv_index(root / "carolina-reels" / "metadata.csv", "file")
    count = 0
    with db() as conn:
        conn.execute("UPDATE assets SET missing=1")
        for category, (folder, extensions) in CATEGORIES.items():
            base = root / folder
            for path in sorted(base.iterdir()):
                if path.suffix.lower() not in extensions or not path.is_file() or path.is_symlink():
                    continue
                resolved = path.resolve()
                if not resolved.is_relative_to(base.resolve()):
                    continue
                relative = path.relative_to(root).as_posix()
                stat = path.stat()
                # Platform IDs survive descriptive filename changes. Composite photo IDs
                # preserve distinct carousel children.
                if category == "photos":
                    source_id = _photo_key(path.name)
                elif category == "reels":
                    source_id = path.stem
                else:
                    info_path = path.with_suffix(".info.json")
                    source_id = (json.loads(info_path.read_text(encoding="utf-8")).get("id")
                                 if info_path.is_file() else None) or path.stem
                asset_id = hashlib.sha256(f"{category}:{source_id}".encode()).hexdigest()[:24]
                title, description, transcript, width, height, duration, source = _metadata(root, category, path, photos, analysis, reels)
                if category == "reels":
                    url = reels.get(path.name, {}).get("instagram_url")
                elif category in {"shorts", "youtube"}:
                    url = json.loads(path.with_suffix(".info.json").read_text(encoding="utf-8")).get("webpage_url") if path.with_suffix(".info.json").is_file() else None
                else:
                    url = None
                conn.execute("""INSERT INTO assets
                    (id,category,relative_path,title,description,transcript,source_url,width,height,duration,size_bytes,mtime_ns,metadata_source,missing)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0)
                    ON CONFLICT(id) DO UPDATE SET title=excluded.title,description=excluded.description,
                    transcript=excluded.transcript,source_url=excluded.source_url,width=excluded.width,
                    height=excluded.height,duration=excluded.duration,size_bytes=excluded.size_bytes,
                    mtime_ns=excluded.mtime_ns,metadata_source=excluded.metadata_source,missing=0""",
                    (asset_id,category,relative,title,description,transcript,url,width,height,duration,stat.st_size,stat.st_mtime_ns,source))
                conn.execute("DELETE FROM assets_fts WHERE id=?", (asset_id,))
                conn.execute("INSERT INTO assets_fts VALUES (?,?,?,?)", (asset_id,title,description,transcript))
                count += 1
    return count


def asset_path(row):
    root = settings.CAROLINA_LIBRARY_ROOT.resolve(strict=True)
    folder = CATEGORIES[row["category"]][0]
    path = (root / row["relative_path"]).resolve(strict=True)
    if not path.is_relative_to(root / folder) or not path.is_file():
        raise FileNotFoundError
    return path

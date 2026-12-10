import sqlite3
import uuid
from datetime import datetime, timezone
from typing import List, Dict, Any
from app.config import settings

class LocalStore:
    def __init__(self):
        self.db_path = settings.CAROLINA_DASHBOARD_DATA_DIR / "carolina_dashboard.db"
        self._init_db()

    def _init_db(self):
        settings.CAROLINA_DASHBOARD_DATA_DIR.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS dashboard_tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    assignee TEXT,
                    category TEXT,
                    due_date TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS dashboard_projects (
                    id TEXT PRIMARY KEY,
                    workspace_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    slug TEXT NOT NULL,
                    description TEXT,
                    created_by INTEGER,
                    created_at TEXT NOT NULL,
                    UNIQUE (workspace_id, slug)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS content_items (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    pillar TEXT NOT NULL,
                    format TEXT NOT NULL,
                    status TEXT NOT NULL,
                    hook_text TEXT,
                    script_body TEXT,
                    cta TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS video_jobs (
                    id TEXT PRIMARY KEY,
                    source_video TEXT NOT NULL,
                    hook_text TEXT,
                    caption_style TEXT,
                    layout TEXT,
                    target_duration INTEGER,
                    status TEXT NOT NULL,
                    progress INTEGER DEFAULT 0,
                    result_url TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS social_posts (
                    id TEXT PRIMARY KEY,
                    content_id TEXT,
                    platform TEXT NOT NULL,
                    status TEXT NOT NULL,
                    text_content TEXT,
                    media_url TEXT,
                    scheduled_for TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

    def _row_to_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return dict(row)

    # --- Tasks ---
    # --- Projects: named tags (project:<slug>) inside a Memlord workspace ---

    def list_projects(self, workspace_id: int) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM dashboard_projects WHERE workspace_id = ? ORDER BY name COLLATE NOCASE",
                (workspace_id,),
            ).fetchall()
            return [self._project(dict(r)) for r in rows]

    def create_project(self, workspace_id: int, name: str, slug: str, description: str | None, created_by: int) -> Dict[str, Any] | None:
        """Returns the new project, or None when the slug already exists in that workspace."""
        item = {
            "id": str(uuid.uuid4()), "workspace_id": workspace_id, "name": name, "slug": slug,
            "description": description, "created_by": created_by,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO dashboard_projects (id, workspace_id, name, slug, description, created_by, created_at) "
                    "VALUES (:id, :workspace_id, :name, :slug, :description, :created_by, :created_at)",
                    item,
                )
        except sqlite3.IntegrityError:
            return None
        return self._project(item)

    @staticmethod
    def _project(row: Dict[str, Any]) -> Dict[str, Any]:
        row["tag"] = f"project:{row['slug']}"
        return row

    def list_tasks(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM dashboard_tasks ORDER BY updated_at DESC").fetchall()
            return [self._row_to_dict(r) for r in rows]

    def create_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        task_id = str(uuid.uuid4())
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO dashboard_tasks (id, title, status, priority, assignee, category, due_date, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (task_id, task["title"], task["status"], task["priority"], task.get("assignee"), task.get("category"), task.get("due_date"), now, now))
        task["id"] = task_id
        task["created_at"] = now
        task["updated_at"] = now
        return task

        now = datetime.now(timezone.utc).isoformat()
        updates["updated_at"] = now
        set_clause = ", ".join([f"{k} = ?" for k in updates.keys()])
        values = list(updates.values()) + [task_id]
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(f"UPDATE dashboard_tasks SET {set_clause} WHERE id = ?", values)
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM dashboard_tasks WHERE id = ?", (task_id,)).fetchone()
            return self._row_to_dict(row) if row else {}

    # --- Content ---
    def list_content(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM content_items ORDER BY updated_at DESC").fetchall()
            return [self._row_to_dict(r) for r in rows]
            
    def create_content(self, item: Dict[str, Any]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        item_id = str(uuid.uuid4())
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO content_items (id, title, pillar, format, status, hook_text, script_body, cta, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (item_id, item["title"], item["pillar"], item["format"], item["status"], item.get("hook_text"), item.get("script_body"), item.get("cta"), now, now))
        item["id"] = item_id
        item["created_at"] = now
        item["updated_at"] = now
        return item
        
        now = datetime.now(timezone.utc).isoformat()
        updates["updated_at"] = now
        set_clause = ", ".join([f"{k} = ?" for k in updates.keys()])
        values = list(updates.values()) + [item_id]
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(f"UPDATE content_items SET {set_clause} WHERE id = ?", values)
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM content_items WHERE id = ?", (item_id,)).fetchone()
            return self._row_to_dict(row) if row else {}

    # --- Video Jobs ---
    def list_video_jobs(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM video_jobs ORDER BY created_at DESC").fetchall()
            return [self._row_to_dict(r) for r in rows]

    def create_video_job(self, job: Dict[str, Any]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        job_id = str(uuid.uuid4())
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO video_jobs (id, source_video, hook_text, caption_style, layout, target_duration, status, progress, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (job_id, job["source_video"], job.get("hook_text"), job.get("caption_style"), job.get("layout"), job.get("target_duration"), "queued", 0, now, now))
        job["id"] = job_id
        job["status"] = "queued"
        job["progress"] = 0
        job["created_at"] = now
        job["updated_at"] = now
        return job

local_store = LocalStore()

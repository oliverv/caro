"""Private encrypted integration state. Never writes to Memlord memories.

SQLite is confined to the single-host beta. All I/O runs outside the event loop.
The directory must live on a persistent private volume in containers.
"""

import asyncio
import json
import os
import time
import uuid
from pathlib import Path

import sqlalchemy as sa
from cryptography.fernet import Fernet
from sqlalchemy.dialects.sqlite import insert

metadata = sa.MetaData()
records = sa.Table(
    "google_records", metadata,
    sa.Column("workspace_id", sa.Integer, primary_key=True),
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("payload", sa.LargeBinary, nullable=False),
    sa.Column("revision", sa.Text, nullable=False),
    sa.Column("expires_at", sa.Float),
    sa.Column("updated_at", sa.Float, nullable=False),
)
audit = sa.Table(
    "google_audit", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("workspace_id", sa.Integer, nullable=False),
    sa.Column("user_id", sa.Integer),
    sa.Column("event", sa.Text, nullable=False),
    sa.Column("created_at", sa.Float, nullable=False),
)


class GoogleStudioStore:
    def __init__(self, directory: Path, encryption_key: bytes):
        self.directory = directory
        self.cipher = Fernet(encryption_key)
        self.engine = None

    def _engine(self):
        if self.engine is None:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            if self.directory.is_symlink():
                raise ValueError("Integration directory must not be a symlink")
            os.chmod(self.directory, 0o700)
            path = self.directory / "google-studio.sqlite3"
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            os.close(fd)
            os.chmod(path, 0o600)
            engine = sa.create_engine(
                sa.URL.create("sqlite", database=str(path)),
                connect_args={"timeout": 15},
            )
            metadata.create_all(engine)
            self.engine = engine
        return self.engine

    def _encode(self, workspace_id: int, key: str, data: dict) -> bytes:
        return self.cipher.encrypt(json.dumps({
            "workspace_id": workspace_id, "key": key, "data": data,
        }).encode())

    def _decode(self, workspace_id: int, key: str, value: bytes) -> dict:
        payload = json.loads(self.cipher.decrypt(value))
        if payload["workspace_id"] != workspace_id or payload["key"] != key:
            raise ValueError("Encrypted record scope mismatch")
        return payload["data"]

    async def get(self, workspace_id: int, key: str) -> tuple[dict, str] | None:
        def run():
            with self._engine().connect() as conn:
                row = conn.execute(sa.select(records).where(
                    records.c.workspace_id == workspace_id, records.c.key == key,
                )).mappings().one_or_none()
            if row is None or (row["expires_at"] and row["expires_at"] < time.time()):
                return None
            return self._decode(workspace_id, key, row["payload"]), row["revision"]
        return await asyncio.to_thread(run)

    async def put(self, workspace_id: int, key: str, data: dict,
                  expires_at: float | None = None, expected: str | None = None) -> bool:
        values = dict(workspace_id=workspace_id, key=key,
                      payload=self._encode(workspace_id, key, data),
                      revision=uuid.uuid4().hex, expires_at=expires_at, updated_at=time.time())
        def run():
            with self._engine().begin() as conn:
                if expected is not None:
                    result = conn.execute(sa.update(records).where(
                        records.c.workspace_id == workspace_id, records.c.key == key,
                        records.c.revision == expected,
                    ).values(**values))
                    return result.rowcount == 1
                statement = insert(records).values(**values)
                conn.execute(statement.on_conflict_do_update(
                    index_elements=[records.c.workspace_id, records.c.key], set_=values,
                ))
                return True
        return await asyncio.to_thread(run)

    async def consume(self, workspace_id: int, key: str) -> dict | None:
        def run():
            with self._engine().begin() as conn:
                row = conn.execute(sa.delete(records).where(
                    records.c.workspace_id == workspace_id, records.c.key == key,
                ).returning(records.c.payload, records.c.expires_at)).mappings().one_or_none()
            if row is None or (row["expires_at"] and row["expires_at"] < time.time()):
                return None
            return self._decode(workspace_id, key, row["payload"])
        return await asyncio.to_thread(run)

    async def event(self, workspace_id: int, user_id: int | None, event: str):
        def run():
            with self._engine().begin() as conn:
                conn.execute(sa.insert(audit).values(
                    workspace_id=workspace_id, user_id=user_id, event=event, created_at=time.time(),
                ))
                conn.execute(sa.delete(audit).where(audit.c.created_at < time.time() - 90 * 86400))
                conn.execute(sa.delete(records).where(records.c.expires_at < time.time()))
        await asyncio.to_thread(run)

    async def usage(self, workspace_id: int) -> dict:
        def run():
            with self._engine().connect() as conn:
                rows = conn.execute(sa.select(audit.c.event, sa.func.count().label("count")).where(
                    audit.c.workspace_id == workspace_id,
                    audit.c.created_at >= time.time() - 86400,
                    audit.c.event.like("request.%"),
                ).group_by(audit.c.event)).mappings().all()
            return {r["event"]: r["count"] for r in rows}
        return await asyncio.to_thread(run)

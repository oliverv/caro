import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)

class CarolinaIntelStorageSettings(BaseSettings):
    storage_dir: Path = Path("data/carolina")

    class Config:
        env_prefix = "CAROLINA_INTEL_"
        env_file = ".env"
        extra = "ignore"

def check_storage_persistence(directory: Path) -> dict[str, Any]:
    in_container = Path("/.dockerenv").exists()
    
    if not directory.exists():
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    
    db_path = directory / "carolina_intelligence.db"
    resolved_dir = directory.resolve()
    
    is_persistent = True
    warning = None

    if in_container:
        try:
            with open("/proc/mounts", "r") as f:
                mounts = f.read()
            if str(resolved_dir) not in mounts and "/app/data" not in mounts:
                is_persistent = False
                warning = "Running in container but storage directory is not a persistent mount."
        except Exception as e:
            logger.warning(f"Could not read /proc/mounts to verify persistence: {e}")

    return {
        "db_path": str(db_path),
        "in_container": in_container,
        "persistent_mount": is_persistent,
        "warning": warning
    }

intel_metadata = sa.MetaData()

provider_accounts = sa.Table(
    "provider_accounts",
    intel_metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("workspace_id", sa.Integer, nullable=False, default=17),
    sa.Column("integration_source", sa.Text, nullable=False),
    sa.Column("platform", sa.Text, nullable=False),
    sa.Column("account_ref", sa.Text, nullable=False),
    sa.Column("external_identity", sa.Text, nullable=False),
    sa.Column("display_name", sa.Text),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("verified", sa.Boolean, nullable=False, default=False),
    sa.Column("metadata_json", sa.Text, nullable=False),
    sa.Column("first_seen_at", sa.Text, nullable=False),
    sa.Column("last_verified_at", sa.Text, nullable=False),
    sa.UniqueConstraint("workspace_id", "integration_source", "platform", "account_ref")
)

platform_snapshots = sa.Table(
    "platform_snapshots",
    intel_metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("workspace_id", sa.Integer, nullable=False),
    sa.Column("integration_source", sa.Text, nullable=False),
    sa.Column("platform", sa.Text, nullable=False),
    sa.Column("capability", sa.Text, nullable=False),
    sa.Column("account_ref", sa.Text, nullable=False),
    sa.Column("external_identity", sa.Text, nullable=False),
    sa.Column("payload_sha256", sa.Text, nullable=False),
    sa.Column("summary_json", sa.Text, nullable=False),
    sa.Column("payload_json", sa.Text, nullable=False),
    sa.Column("observed_at", sa.Text, nullable=False),
    sa.Column("stored_at", sa.Text, nullable=False),
    sa.Column("actor_user_id", sa.Integer, nullable=False),
    sa.Column("retention_days", sa.Integer, nullable=False, default=365),
    sa.UniqueConstraint("workspace_id", "integration_source", "platform", "capability", "payload_sha256"),
    sa.Index("idx_platform_snapshots_workspace_platform_observed", "workspace_id", "platform", "observed_at")
)

historical_metrics = sa.Table(
    "historical_metrics",
    intel_metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("snapshot_id", sa.Integer, sa.ForeignKey("platform_snapshots.id", ondelete="CASCADE"), nullable=False),
    sa.Column("workspace_id", sa.Integer, nullable=False),
    sa.Column("integration_source", sa.Text, nullable=False),
    sa.Column("platform", sa.Text, nullable=False),
    sa.Column("external_identity", sa.Text, nullable=False),
    sa.Column("metric_name", sa.Text, nullable=False),
    sa.Column("metric_value", sa.Float),
    sa.Column("metric_text", sa.Text),
    sa.Column("observed_at", sa.Text, nullable=False),
    sa.UniqueConstraint("snapshot_id", "metric_name"),
    sa.Index("idx_historical_metrics_search", "workspace_id", "platform", "metric_name", "observed_at")
)

content_metadata = sa.Table(
    "content_metadata",
    intel_metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("workspace_id", sa.Integer, nullable=False),
    sa.Column("integration_source", sa.Text, nullable=False),
    sa.Column("platform", sa.Text, nullable=False),
    sa.Column("external_content_id", sa.Text, nullable=False),
    sa.Column("content_type", sa.Text, nullable=False),
    sa.Column("title", sa.Text),
    sa.Column("published_at", sa.Text),
    sa.Column("metrics_json", sa.Text, nullable=False),
    sa.Column("observed_at", sa.Text, nullable=False),
    sa.UniqueConstraint("workspace_id", "integration_source", "platform", "external_content_id")
)

analytics_reports = sa.Table(
    "analytics_reports",
    intel_metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("snapshot_id", sa.Integer, sa.ForeignKey("platform_snapshots.id", ondelete="CASCADE")),
    sa.Column("workspace_id", sa.Integer, nullable=False),
    sa.Column("integration_source", sa.Text, nullable=False),
    sa.Column("platform", sa.Text, nullable=False),
    sa.Column("report_type", sa.Text, nullable=False),
    sa.Column("period_start", sa.Text),
    sa.Column("period_end", sa.Text),
    sa.Column("report_sha256", sa.Text, nullable=False),
    sa.Column("report_json", sa.Text, nullable=False),
    sa.Column("observed_at", sa.Text, nullable=False),
    sa.UniqueConstraint("workspace_id", "integration_source", "platform", "report_type", "report_sha256")
)

sync_history = sa.Table(
    "sync_history",
    intel_metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("workspace_id", sa.Integer, nullable=False),
    sa.Column("integration_source", sa.Text, nullable=False),
    sa.Column("platform", sa.Text, nullable=False),
    sa.Column("capability", sa.Text, nullable=False),
    sa.Column("account_ref", sa.Text),
    sa.Column("actor_user_id", sa.Integer, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("snapshot_id", sa.Integer),
    sa.Column("detail", sa.Text),
    sa.Column("created_at", sa.Text, nullable=False),
    sa.Index("idx_sync_history_workspace_created", "workspace_id", "created_at")
)


class CarolinaIntelligenceStore:
    def __init__(self):
        self.settings = CarolinaIntelStorageSettings()
        self.storage_info = check_storage_persistence(self.settings.storage_dir)
        db_path = self.storage_info["db_path"]
        
        self.engine = sa.create_engine(f"sqlite:///{db_path}")
        self._init_sqlite(self.engine)
        intel_metadata.create_all(self.engine)
        
        # Ensure 0o600 for the db file
        if Path(db_path).exists():
            os.chmod(db_path, 0o600)
            
        self.lock = asyncio.Lock()
        
    def _init_sqlite(self, engine):
        from sqlalchemy import event
        @event.listens_for(engine, "connect")
        def set_sqlite_pragma(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.close()

    def _sanitize_payload(self, obj: Any) -> Any:
        if isinstance(obj, dict):
            sanitized = {}
            for k, v in obj.items():
                k_lower = k.lower()
                if any(sec in k_lower for sec in ["access_token", "refresh_token", "id_token", "client_secret", "api_key", "authorization", "cookie", "downloadurl"]):
                    sanitized[k] = "[REDACTED]"
                else:
                    sanitized[k] = self._sanitize_payload(v)
            return sanitized
        elif isinstance(obj, list):
            return [self._sanitize_payload(v) for v in obj]
        return obj

    def _record_sync_sync(
        self,
        *,
        workspace_id: int,
        integration_source: str,
        platform: str,
        capability: str,
        account_ref: str,
        external_identity: str,
        display_name: str | None,
        summary: dict,
        raw_payload: dict,
        actor_user_id: int,
        observed_at: str,
        metrics: dict[str, float | int | str] | None = None,
        content_items: list[dict] | None = None,
        report: dict | None = None
    ) -> dict[str, Any]:
        
        sanitized_summary = self._sanitize_payload(summary)
        sanitized_payload = self._sanitize_payload(raw_payload)
        
        canonical_str = json.dumps({"summary": sanitized_summary, "payload": sanitized_payload}, sort_keys=True)
        payload_sha256 = hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()
        
        now_str = datetime.now(timezone.utc).isoformat()
        
        with self.engine.begin() as conn:
            # 1. Upsert provider account
            acc_stmt = sa.select(provider_accounts.c.id).where(
                provider_accounts.c.workspace_id == workspace_id,
                provider_accounts.c.integration_source == integration_source,
                provider_accounts.c.platform == platform,
                provider_accounts.c.account_ref == account_ref
            )
            acc_row = conn.execute(acc_stmt).first()
            if not acc_row:
                conn.execute(provider_accounts.insert().values(
                    workspace_id=workspace_id,
                    integration_source=integration_source,
                    platform=platform,
                    account_ref=account_ref,
                    external_identity=external_identity,
                    display_name=display_name,
                    status="active",
                    verified=True,
                    metadata_json="{}",
                    first_seen_at=now_str,
                    last_verified_at=now_str
                ))
            else:
                conn.execute(provider_accounts.update().where(
                    provider_accounts.c.id == acc_row.id
                ).values(
                    external_identity=external_identity,
                    display_name=display_name,
                    last_verified_at=now_str,
                    verified=True
                ))
            
            # 2. Insert Snapshot
            snap_stmt = sa.select(platform_snapshots.c.id).where(
                platform_snapshots.c.workspace_id == workspace_id,
                platform_snapshots.c.integration_source == integration_source,
                platform_snapshots.c.platform == platform,
                platform_snapshots.c.capability == capability,
                platform_snapshots.c.payload_sha256 == payload_sha256
            )
            snap_row = conn.execute(snap_stmt).first()
            
            created = False
            snapshot_id = None
            if snap_row:
                snapshot_id = snap_row.id
            else:
                res = conn.execute(platform_snapshots.insert().values(
                    workspace_id=workspace_id,
                    integration_source=integration_source,
                    platform=platform,
                    capability=capability,
                    account_ref=account_ref,
                    external_identity=external_identity,
                    payload_sha256=payload_sha256,
                    summary_json=json.dumps(sanitized_summary),
                    payload_json=json.dumps(sanitized_payload),
                    observed_at=observed_at,
                    stored_at=now_str,
                    actor_user_id=actor_user_id,
                    retention_days=365
                ))
                if res.inserted_primary_key:
                    snapshot_id = res.inserted_primary_key[0]
                else:
                    snapshot_id = None
                created = True

            # 3. Metrics
            if created and metrics:
                for k, v in metrics.items():
                    val, txt = None, None
                    if isinstance(v, (int, float)):
                        val = float(v)
                    else:
                        txt = str(v)
                    conn.execute(historical_metrics.insert().values(
                        snapshot_id=snapshot_id,
                        workspace_id=workspace_id,
                        integration_source=integration_source,
                        platform=platform,
                        external_identity=external_identity,
                        metric_name=k,
                        metric_value=val,
                        metric_text=txt,
                        observed_at=observed_at
                    ))

            # 4. Content Metadata
            if content_items:
                for item in content_items:
                    cid = item.get("external_content_id")
                    if not cid:
                        continue
                    cm_stmt = sa.select(content_metadata.c.id).where(
                        content_metadata.c.workspace_id == workspace_id,
                        content_metadata.c.integration_source == integration_source,
                        content_metadata.c.platform == platform,
                        content_metadata.c.external_content_id == cid
                    )
                    cm_row = conn.execute(cm_stmt).first()
                    m_json = json.dumps(item.get("metrics", {}))
                    if cm_row:
                        conn.execute(content_metadata.update().where(
                            content_metadata.c.id == cm_row.id
                        ).values(
                            title=item.get("title"),
                            metrics_json=m_json,
                            observed_at=observed_at
                        ))
                    else:
                        conn.execute(content_metadata.insert().values(
                            workspace_id=workspace_id,
                            integration_source=integration_source,
                            platform=platform,
                            external_content_id=cid,
                            content_type=item.get("content_type", "unknown"),
                            title=item.get("title"),
                            published_at=item.get("published_at"),
                            metrics_json=m_json,
                            observed_at=observed_at
                        ))
            
            # 5. Analytics Report
            if created and report:
                report_sanitized = self._sanitize_payload(report)
                r_json = json.dumps(report_sanitized, sort_keys=True)
                r_sha = hashlib.sha256(r_json.encode("utf-8")).hexdigest()
                rtype = report.get("report_type", "unknown")
                
                ar_stmt = sa.select(analytics_reports.c.id).where(
                    analytics_reports.c.workspace_id == workspace_id,
                    analytics_reports.c.integration_source == integration_source,
                    analytics_reports.c.platform == platform,
                    analytics_reports.c.report_type == rtype,
                    analytics_reports.c.report_sha256 == r_sha
                )
                if not conn.execute(ar_stmt).first():
                    conn.execute(analytics_reports.insert().values(
                        snapshot_id=snapshot_id,
                        workspace_id=workspace_id,
                        integration_source=integration_source,
                        platform=platform,
                        report_type=rtype,
                        period_start=report.get("period_start"),
                        period_end=report.get("period_end"),
                        report_sha256=r_sha,
                        report_json=r_json,
                        observed_at=observed_at
                    ))

            # 6. Sync History
            conn.execute(sync_history.insert().values(
                workspace_id=workspace_id,
                integration_source=integration_source,
                platform=platform,
                capability=capability,
                account_ref=account_ref,
                actor_user_id=actor_user_id,
                status="stored" if created else "deduplicated",
                snapshot_id=snapshot_id,
                detail=f"Payload {payload_sha256[:8]}",
                created_at=now_str
            ))
            
        return {
            "snapshot_id": snapshot_id,
            "created": created,
            "payload_sha256": payload_sha256,
            "observed_at": observed_at,
            "integration_source": integration_source,
            "platform": platform
        }

    async def record_sync(self, **kwargs) -> dict[str, Any]:
        async with self.lock:
            return await asyncio.to_thread(self._record_sync_sync, **kwargs)

    def _list_history_sync(self, workspace_id: int, platform: str | None, integration_source: str | None, limit: int) -> dict[str, Any]:
        with self.engine.connect() as conn:
            snap_q = sa.select(platform_snapshots).where(platform_snapshots.c.workspace_id == workspace_id).order_by(platform_snapshots.c.id.desc()).limit(limit)
            if platform:
                snap_q = snap_q.where(platform_snapshots.c.platform == platform)
            if integration_source:
                snap_q = snap_q.where(platform_snapshots.c.integration_source == integration_source)
            snapshots = [dict(row._mapping) for row in conn.execute(snap_q)]
            
            metrics_q = sa.select(historical_metrics).where(historical_metrics.c.workspace_id == workspace_id).order_by(historical_metrics.c.id.desc()).limit(limit)
            metrics = [dict(row._mapping) for row in conn.execute(metrics_q)]
            
            acc_q = sa.select(provider_accounts).where(provider_accounts.c.workspace_id == workspace_id)
            accounts = [dict(row._mapping) for row in conn.execute(acc_q)]
            
            history_q = sa.select(sync_history).where(sync_history.c.workspace_id == workspace_id).order_by(sync_history.c.id.desc()).limit(limit)
            history = [dict(row._mapping) for row in conn.execute(history_q)]

            # Table counts
            t_counts = {}
            for t in [platform_snapshots, historical_metrics, provider_accounts, content_metadata, analytics_reports, sync_history]:
                t_counts[t.name] = conn.execute(sa.select(sa.func.count()).select_from(t)).scalar()
            
            health = {
                "storage": self.storage_info,
                "table_counts": t_counts,
            }
            
            # Simple provider comparison for YouTube and Google
            comp = {}
            
            return {
                "snapshots": snapshots,
                "metrics": metrics,
                "provider_accounts": accounts,
                "sync_history": history,
                "provider_comparison": comp,
                "storage_health": health
            }

    async def list_history(self, workspace_id: int = 17, platform: str | None = None, integration_source: str | None = None, limit: int = 50) -> dict[str, Any]:
        async with self.lock:
            return await asyncio.to_thread(self._list_history_sync, workspace_id, platform, integration_source, limit)

intel_store = CarolinaIntelligenceStore()

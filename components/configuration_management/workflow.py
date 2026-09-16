from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from .change_control import (
    ActorIdentity,
    ApprovalRecord,
    ChangePolicyError,
    ConfigurationChangeRequest,
    ConfigurationChangeResult,
    ConfigurationChangeService,
    ConfigurationConflictError,
    FieldChange,
    IdentityKind,
    canonical_json_hash,
)


class WorkflowStateError(RuntimeError):
    """Raised when a configuration-change workflow transition is invalid."""


class ConfigurationChangeStatus(StrEnum):
    READY = "READY"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    COMPLETED = "COMPLETED"


@dataclass(frozen=True)
class ConfigurationChangeRecord:
    request_id: str
    change_id: str
    correlation_id: str
    platform: str
    environment: str
    release_id: str | None
    emergency_change_id: str | None
    requester: ActorIdentity
    reason: str
    before_hash: str
    after_hash: str
    changes: tuple[FieldChange, ...]
    status: ConfigurationChangeStatus
    requested_at: datetime
    approval: ApprovalRecord | None = None
    completed_at: datetime | None = None


class ConfigurationChangeStore(Protocol):
    def create(self, record: ConfigurationChangeRecord) -> None: ...
    def get(self, request_id: str) -> ConfigurationChangeRecord: ...
    def update(self, record: ConfigurationChangeRecord) -> None: ...
    def recent(self, limit: int = 50) -> list[ConfigurationChangeRecord]: ...


class InMemoryConfigurationChangeStore:
    def __init__(self) -> None:
        self._records: dict[str, ConfigurationChangeRecord] = {}

    def create(self, record: ConfigurationChangeRecord) -> None:
        if record.request_id in self._records:
            raise WorkflowStateError(f"request already exists: {record.request_id}")
        self._records[record.request_id] = record

    def get(self, request_id: str) -> ConfigurationChangeRecord:
        try:
            return self._records[request_id]
        except KeyError as exc:
            raise KeyError(f"unknown configuration change request: {request_id}") from exc

    def update(self, record: ConfigurationChangeRecord) -> None:
        if record.request_id not in self._records:
            raise KeyError(f"unknown configuration change request: {record.request_id}")
        self._records[record.request_id] = record

    def recent(self, limit: int = 50) -> list[ConfigurationChangeRecord]:
        if limit <= 0:
            return []
        return sorted(
            self._records.values(),
            key=lambda item: item.requested_at,
            reverse=True,
        )[:limit]


class SQLiteConfigurationChangeStore:
    """Durable workflow metadata store. Desired config and credentials are never persisted."""

    def __init__(self, database_path: str | Path) -> None:
        self._database_path = str(database_path)
        self._lock = threading.Lock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._database_path, timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS configuration_change_requests (
                    request_id TEXT PRIMARY KEY,
                    change_id TEXT NOT NULL,
                    correlation_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    environment TEXT NOT NULL,
                    release_id TEXT,
                    emergency_change_id TEXT,
                    before_hash TEXT NOT NULL,
                    after_hash TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cfg_change_status "
                "ON configuration_change_requests(status)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cfg_change_release "
                "ON configuration_change_requests(release_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cfg_change_emergency "
                "ON configuration_change_requests(emergency_change_id)"
            )

    def create(self, record: ConfigurationChangeRecord) -> None:
        with self._lock, self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO configuration_change_requests (
                        request_id, change_id, correlation_id, status, environment,
                        release_id, emergency_change_id, before_hash, after_hash,
                        requested_at, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._row_values(record),
                )
            except sqlite3.IntegrityError as exc:
                raise WorkflowStateError(
                    f"request already exists: {record.request_id}"
                ) from exc

    def get(self, request_id: str) -> ConfigurationChangeRecord:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM configuration_change_requests "
                "WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"unknown configuration change request: {request_id}")
        return _record_from_json(row[0])

    def update(self, record: ConfigurationChangeRecord) -> None:
        with self._lock, self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE configuration_change_requests
                SET status = ?, release_id = ?, emergency_change_id = ?,
                    before_hash = ?, after_hash = ?, payload_json = ?
                WHERE request_id = ?
                """,
                (
                    record.status.value,
                    record.release_id,
                    record.emergency_change_id,
                    record.before_hash,
                    record.after_hash,
                    _record_to_json(record),
                    record.request_id,
                ),
            )
            if cursor.rowcount != 1:
                raise KeyError(
                    f"unknown configuration change request: {record.request_id}"
                )

    def recent(self, limit: int = 50) -> list[ConfigurationChangeRecord]:
        if limit <= 0:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM configuration_change_requests "
                "ORDER BY requested_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_record_from_json(row[0]) for row in rows]

    @staticmethod
    def _row_values(record: ConfigurationChangeRecord) -> tuple[Any, ...]:
        return (
            record.request_id,
            record.change_id,
            record.correlation_id,
            record.status.value,
            record.environment,
            record.release_id,
            record.emergency_change_id,
            record.before_hash,
            record.after_hash,
            record.requested_at.isoformat(),
            _record_to_json(record),
        )


class ConfigurationApprovalWorkflow:
    """
    Stateful approval orchestration around ConfigurationChangeService.

    The store contains only metadata, hashes and redacted diffs. The desired
    configuration must be resubmitted for apply and is verified against the
    approved hash before any upstream write.
    """

    def __init__(
        self,
        change_service: ConfigurationChangeService,
        store: ConfigurationChangeStore,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._change_service = change_service
        self._store = store
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def create_request(
        self,
        *,
        platform: str,
        environment: str,
        requester: ActorIdentity,
        reason: str,
        new_config: Mapping[str, Any],
        preview_before_hash: str,
        preview_after_hash: str,
        token: str,
        release_id: str | None = None,
        emergency_change_id: str | None = None,
    ) -> ConfigurationChangeRecord:
        self._change_service.validate_draft(
            environment=environment,
            actor=requester,
            reason=reason,
            new_config=new_config,
            release_id=release_id,
            emergency_change_id=emergency_change_id,
        )

        preview = self._change_service.preview_change(
            platform=platform,
            environment=environment,
            new_config=new_config,
            token=token,
        )
        if preview.before_hash != preview_before_hash:
            raise ConfigurationConflictError(
                "configuration changed after preview; refresh before requesting approval"
            )
        if preview.after_hash != preview_after_hash:
            raise ChangePolicyError(
                "desired configuration no longer matches the reviewed preview hash"
            )

        protected = self._change_service.policy.is_protected(environment)
        status = (
            ConfigurationChangeStatus.PENDING_APPROVAL
            if protected
            else ConfigurationChangeStatus.READY
        )
        record = ConfigurationChangeRecord(
            request_id=f"cfgreq-{uuid.uuid4().hex}",
            change_id=f"cfg-{uuid.uuid4().hex}",
            correlation_id=str(uuid.uuid4()),
            platform=platform,
            environment=environment,
            release_id=_clean_optional(release_id),
            emergency_change_id=_clean_optional(emergency_change_id),
            requester=requester,
            reason=reason.strip(),
            before_hash=preview.before_hash,
            after_hash=preview.after_hash,
            changes=preview.changes,
            status=status,
            requested_at=self._clock(),
        )
        self._store.create(record)
        return record

    def approve(
        self,
        request_id: str,
        *,
        approver: ActorIdentity,
        method: str = "manual",
        reference: str | None = None,
    ) -> ConfigurationChangeRecord:
        record = self._store.get(request_id)
        if record.status is not ConfigurationChangeStatus.PENDING_APPROVAL:
            raise WorkflowStateError(
                f"request {request_id} is not pending approval"
            )

        self._change_service.validate_approval_actor(
            environment=record.environment,
            requester=record.requester,
            approver=approver,
        )
        approval = ApprovalRecord(
            approver=approver,
            approved_at=self._clock(),
            method=method,
            reference=reference,
            approved_after_hash=record.after_hash,
        )
        updated = replace(
            record,
            approval=approval,
            status=ConfigurationChangeStatus.APPROVED,
        )
        self._store.update(updated)
        return updated

    def apply(
        self,
        request_id: str,
        *,
        new_config: Mapping[str, Any],
        token: str,
    ) -> ConfigurationChangeResult:
        record = self._store.get(request_id)
        protected = self._change_service.policy.is_protected(record.environment)

        allowed_states = {ConfigurationChangeStatus.READY}
        if protected:
            allowed_states = {ConfigurationChangeStatus.APPROVED}
        elif record.status is ConfigurationChangeStatus.APPROVED:
            allowed_states.add(ConfigurationChangeStatus.APPROVED)

        if record.status not in allowed_states:
            raise WorkflowStateError(
                f"request {request_id} cannot be applied from state {record.status.value}"
            )
        if canonical_json_hash(new_config) != record.after_hash:
            raise ChangePolicyError(
                "submitted configuration does not match the reviewed/approved hash"
            )

        request = ConfigurationChangeRequest(
            platform=record.platform,
            environment=record.environment,
            actor=record.requester,
            new_config=new_config,
            reason=record.reason,
            release_id=record.release_id,
            emergency_change_id=record.emergency_change_id,
            approval=record.approval,
            expected_current_hash=record.before_hash,
            correlation_id=record.correlation_id,
            change_id=record.change_id,
        )
        result = self._change_service.apply_change(request, token=token)
        self._store.update(
            replace(
                record,
                status=ConfigurationChangeStatus.COMPLETED,
                completed_at=self._clock(),
            )
        )
        return result

    def get(self, request_id: str) -> ConfigurationChangeRecord:
        return self._store.get(request_id)

    def recent(self, limit: int = 50) -> list[ConfigurationChangeRecord]:
        return self._store.recent(limit)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _record_to_json(record: ConfigurationChangeRecord) -> str:
    payload = asdict(record)
    payload["status"] = record.status.value
    payload["requested_at"] = record.requested_at.isoformat()
    payload["completed_at"] = (
        record.completed_at.isoformat() if record.completed_at else None
    )
    payload["requester"]["identity_kind"] = record.requester.identity_kind.value
    if record.approval:
        payload["approval"]["approved_at"] = record.approval.approved_at.isoformat()
        payload["approval"]["approver"]["identity_kind"] = (
            record.approval.approver.identity_kind.value
        )
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)


def _record_from_json(payload_json: str) -> ConfigurationChangeRecord:
    payload = json.loads(payload_json)
    requester_payload = payload["requester"]
    requester = ActorIdentity(
        actor_id=requester_payload["actor_id"],
        display_name=requester_payload.get("display_name"),
        source=requester_payload.get("source", "operations-portal"),
        identity_kind=IdentityKind(requester_payload.get("identity_kind", "human")),
    )

    approval_payload = payload.get("approval")
    approval = None
    if approval_payload:
        approver_payload = approval_payload["approver"]
        approval = ApprovalRecord(
            approver=ActorIdentity(
                actor_id=approver_payload["actor_id"],
                display_name=approver_payload.get("display_name"),
                source=approver_payload.get("source", "operations-portal"),
                identity_kind=IdentityKind(
                    approver_payload.get("identity_kind", "human")
                ),
            ),
            approved_at=datetime.fromisoformat(approval_payload["approved_at"]),
            method=approval_payload.get("method", "manual"),
            reference=approval_payload.get("reference"),
            approved_after_hash=approval_payload.get("approved_after_hash"),
        )

    changes = tuple(FieldChange(**item) for item in payload.get("changes", []))
    completed_at = payload.get("completed_at")
    return ConfigurationChangeRecord(
        request_id=payload["request_id"],
        change_id=payload["change_id"],
        correlation_id=payload["correlation_id"],
        platform=payload["platform"],
        environment=payload["environment"],
        release_id=payload.get("release_id"),
        emergency_change_id=payload.get("emergency_change_id"),
        requester=requester,
        reason=payload["reason"],
        before_hash=payload["before_hash"],
        after_hash=payload["after_hash"],
        changes=changes,
        status=ConfigurationChangeStatus(payload["status"]),
        requested_at=datetime.fromisoformat(payload["requested_at"]),
        approval=approval,
        completed_at=datetime.fromisoformat(completed_at) if completed_at else None,
    )

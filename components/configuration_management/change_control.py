from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from .servicestore import ServiceStoreClient, compute_diff, flatten_json


REDACTED = "***REDACTED***"


class ChangePolicyError(ValueError):
    """Raised when a requested configuration change violates change policy."""


class ConfigurationConflictError(RuntimeError):
    """Raised when the current upstream configuration no longer matches the caller's baseline."""


@dataclass(frozen=True)
class ActorIdentity:
    actor_id: str
    display_name: str | None = None
    source: str = "operations-portal"

    def __post_init__(self) -> None:
        if not self.actor_id or not self.actor_id.strip():
            raise ValueError("actor_id must not be empty")
        if not self.source or not self.source.strip():
            raise ValueError("source must not be empty")


@dataclass(frozen=True)
class ApprovalRecord:
    approver: ActorIdentity
    approved_at: datetime
    method: str = "manual"
    reference: str | None = None
    approved_after_hash: str | None = None

    def __post_init__(self) -> None:
        if self.approved_at.tzinfo is None or self.approved_at.utcoffset() is None:
            raise ValueError("approved_at must be timezone-aware")
        if not self.method or not self.method.strip():
            raise ValueError("approval method must not be empty")


@dataclass(frozen=True)
class ConfigurationChangePolicy:
    require_release_id: bool = True
    protected_environments: frozenset[str] = field(
        default_factory=lambda: frozenset({"prod", "production"})
    )
    require_approval_for_protected: bool = True
    disallow_self_approval_for_protected: bool = True
    require_expected_hash_for_protected: bool = True
    require_approval_hash_for_protected: bool = True

    def is_protected(self, environment: str) -> bool:
        return environment.casefold() in {
            item.casefold() for item in self.protected_environments
        }


@dataclass(frozen=True)
class ConfigurationChangeRequest:
    platform: str
    environment: str
    release_id: str
    actor: ActorIdentity
    new_config: Mapping[str, Any]
    reason: str
    approval: ApprovalRecord | None = None
    expected_current_hash: str | None = None
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    change_id: str = field(default_factory=lambda: f"cfg-{uuid.uuid4().hex}")


@dataclass(frozen=True)
class FieldChange:
    path: str
    operation: str
    old_value: Any = None
    new_value: Any = None


class AuditEventType(StrEnum):
    VALIDATED = "VALIDATED"
    APPLIED = "APPLIED"
    FAILED = "FAILED"
    NO_CHANGE = "NO_CHANGE"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class ConfigurationAuditEvent:
    event_id: str
    change_id: str
    correlation_id: str
    event_type: AuditEventType
    occurred_at: datetime
    release_id: str
    platform: str
    environment: str
    actor_id: str
    actor_display_name: str | None
    actor_source: str
    approver_id: str | None
    approval_method: str | None
    approval_reference: str | None
    approved_at: datetime | None
    approved_after_hash: str | None
    reason: str
    before_hash: str | None
    after_hash: str | None
    changes: tuple[FieldChange, ...]
    error: str | None = None


class AuditSink(Protocol):
    def append(self, event: ConfigurationAuditEvent) -> None: ...


class InMemoryAuditSink:
    def __init__(self) -> None:
        self.events: list[ConfigurationAuditEvent] = []

    def append(self, event: ConfigurationAuditEvent) -> None:
        self.events.append(event)


class SQLiteAuditSink:
    """Small durable append-only audit adapter suitable for the initial control-plane implementation."""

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
                CREATE TABLE IF NOT EXISTS configuration_audit_events (
                    event_id TEXT PRIMARY KEY,
                    change_id TEXT NOT NULL,
                    correlation_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    release_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    environment TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cfg_audit_change_id "
                "ON configuration_audit_events(change_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cfg_audit_release_id "
                "ON configuration_audit_events(release_id)"
            )

    def append(self, event: ConfigurationAuditEvent) -> None:
        payload = _event_to_json(event)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO configuration_audit_events (
                    event_id, change_id, correlation_id, event_type, occurred_at,
                    release_id, platform, environment, actor_id, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.change_id,
                    event.correlation_id,
                    event.event_type.value,
                    event.occurred_at.isoformat(),
                    event.release_id,
                    event.platform,
                    event.environment,
                    event.actor_id,
                    payload,
                ),
            )


class SensitiveValueRedactor:
    def __init__(self, sensitive_terms: tuple[str, ...] | None = None) -> None:
        self._terms = tuple(
            term.casefold()
            for term in (
                sensitive_terms
                or (
                    "password",
                    "passwd",
                    "pwd",
                    "secret",
                    "token",
                    "api_key",
                    "apikey",
                    "authorization",
                    "connectionstring",
                    "connection_string",
                    "privatekey",
                    "private_key",
                    "clientsecret",
                    "client_secret",
                )
            )
        )

    def redact(self, path: str, value: Any) -> Any:
        normalized_path = path.casefold().replace("-", "_")
        if any(term in normalized_path for term in self._terms):
            return REDACTED
        if isinstance(value, str) and len(value) > 2048:
            return value[:2048] + "…[truncated]"
        return value


@dataclass(frozen=True)
class ConfigurationChangePreview:
    platform: str
    environment: str
    before_hash: str
    after_hash: str
    changes: tuple[FieldChange, ...]


@dataclass(frozen=True)
class ConfigurationChangeResult:
    change_id: str
    correlation_id: str
    release_id: str
    applied: bool
    before_hash: str
    after_hash: str
    changes: tuple[FieldChange, ...]


class ConfigurationChangeService:
    def __init__(
        self,
        client: ServiceStoreClient,
        audit_sink: AuditSink,
        *,
        policy: ConfigurationChangePolicy | None = None,
        redactor: SensitiveValueRedactor | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._client = client
        self._audit_sink = audit_sink
        self._policy = policy or ConfigurationChangePolicy()
        self._redactor = redactor or SensitiveValueRedactor()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def preview_change(
        self,
        *,
        platform: str,
        environment: str,
        new_config: Mapping[str, Any],
        token: str,
    ) -> ConfigurationChangePreview:
        if not isinstance(new_config, Mapping):
            raise ChangePolicyError("new_config must be a mapping/object")
        current = self._client.fetch_configuration(
            platform=platform,
            environment=environment,
            token=token,
        )
        return ConfigurationChangePreview(
            platform=platform,
            environment=environment,
            before_hash=canonical_json_hash(current),
            after_hash=canonical_json_hash(new_config),
            changes=build_field_changes(current, new_config, self._redactor),
        )

    def apply_change(
        self,
        request: ConfigurationChangeRequest,
        *,
        token: str,
    ) -> ConfigurationChangeResult:
        self._validate_request(request)

        current = self._client.fetch_configuration(
            platform=request.platform,
            environment=request.environment,
            token=token,
        )
        before_hash = canonical_json_hash(current)
        after_hash = canonical_json_hash(request.new_config)
        changes = build_field_changes(current, request.new_config, self._redactor)

        if self._policy.is_protected(request.environment):
            if (
                self._policy.require_expected_hash_for_protected
                and not request.expected_current_hash
            ):
                raise ChangePolicyError(
                    "protected-environment changes require an expected_current_hash from preview"
                )
            if (
                self._policy.require_approval_hash_for_protected
                and request.approval is not None
                and not request.approval.approved_after_hash
            ):
                raise ChangePolicyError(
                    "protected-environment approval must be bound to an approved_after_hash"
                )
            if (
                request.approval is not None
                and request.approval.approved_after_hash
                and request.approval.approved_after_hash != after_hash
            ):
                raise ChangePolicyError(
                    "approval does not match the desired configuration hash"
                )

        if request.expected_current_hash and request.expected_current_hash != before_hash:
            error = (
                "Configuration changed after the caller's baseline was captured; "
                "refresh and review the new diff before applying."
            )
            self._append_event(
                request,
                AuditEventType.REJECTED,
                before_hash=before_hash,
                after_hash=after_hash,
                changes=changes,
                error=error,
            )
            raise ConfigurationConflictError(error)

        if not changes:
            self._append_event(
                request,
                AuditEventType.NO_CHANGE,
                before_hash=before_hash,
                after_hash=after_hash,
                changes=changes,
            )
            return ConfigurationChangeResult(
                change_id=request.change_id,
                correlation_id=request.correlation_id,
                release_id=request.release_id,
                applied=False,
                before_hash=before_hash,
                after_hash=after_hash,
                changes=changes,
            )

        self._append_event(
            request,
            AuditEventType.VALIDATED,
            before_hash=before_hash,
            after_hash=after_hash,
            changes=changes,
        )

        try:
            self._client.set_configuration(
                platform=request.platform,
                environment=request.environment,
                token=token,
                config=request.new_config,
            )
        except Exception as exc:
            self._append_event(
                request,
                AuditEventType.FAILED,
                before_hash=before_hash,
                after_hash=after_hash,
                changes=changes,
                error=f"{type(exc).__name__}: {exc}",
            )
            raise

        self._append_event(
            request,
            AuditEventType.APPLIED,
            before_hash=before_hash,
            after_hash=after_hash,
            changes=changes,
        )
        return ConfigurationChangeResult(
            change_id=request.change_id,
            correlation_id=request.correlation_id,
            release_id=request.release_id,
            applied=True,
            before_hash=before_hash,
            after_hash=after_hash,
            changes=changes,
        )

    def _validate_request(self, request: ConfigurationChangeRequest) -> None:
        if self._policy.require_release_id and not request.release_id.strip():
            raise ChangePolicyError("release_id is required for configuration changes")
        if not request.reason or not request.reason.strip():
            raise ChangePolicyError("reason is required for configuration changes")
        if not isinstance(request.new_config, Mapping):
            raise ChangePolicyError("new_config must be a mapping/object")

        if self._policy.is_protected(request.environment):
            if self._policy.require_approval_for_protected and request.approval is None:
                raise ChangePolicyError(
                    f"approval is required for protected environment {request.environment!r}"
                )
            if (
                self._policy.disallow_self_approval_for_protected
                and request.approval is not None
                and request.approval.approver.actor_id == request.actor.actor_id
            ):
                raise ChangePolicyError(
                    "requester cannot approve their own protected-environment change"
                )

    def _append_event(
        self,
        request: ConfigurationChangeRequest,
        event_type: AuditEventType,
        *,
        before_hash: str | None,
        after_hash: str | None,
        changes: tuple[FieldChange, ...],
        error: str | None = None,
    ) -> None:
        approval = request.approval
        self._audit_sink.append(
            ConfigurationAuditEvent(
                event_id=str(uuid.uuid4()),
                change_id=request.change_id,
                correlation_id=request.correlation_id,
                event_type=event_type,
                occurred_at=self._clock(),
                release_id=request.release_id,
                platform=request.platform,
                environment=request.environment,
                actor_id=request.actor.actor_id,
                actor_display_name=request.actor.display_name,
                actor_source=request.actor.source,
                approver_id=approval.approver.actor_id if approval else None,
                approval_method=approval.method if approval else None,
                approval_reference=approval.reference if approval else None,
                approved_at=approval.approved_at if approval else None,
                approved_after_hash=approval.approved_after_hash if approval else None,
                reason=request.reason,
                before_hash=before_hash,
                after_hash=after_hash,
                changes=changes,
                error=error,
            )
        )


def canonical_json_hash(value: Any) -> str:
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def build_field_changes(
    original: Any,
    current: Any,
    redactor: SensitiveValueRedactor | None = None,
) -> tuple[FieldChange, ...]:
    redactor = redactor or SensitiveValueRedactor()
    diff = compute_diff(original, current)
    old_flat = flatten_json(original)
    new_flat = flatten_json(current)
    changes: list[FieldChange] = []

    for path in sorted(diff.added):
        changes.append(
            FieldChange(
                path=path,
                operation="added",
                new_value=redactor.redact(path, new_flat[path]),
            )
        )
    for path in sorted(diff.removed):
        changes.append(
            FieldChange(
                path=path,
                operation="removed",
                old_value=redactor.redact(path, old_flat[path]),
            )
        )
    for path in sorted(diff.modified):
        changes.append(
            FieldChange(
                path=path,
                operation="modified",
                old_value=redactor.redact(path, old_flat[path]),
                new_value=redactor.redact(path, new_flat[path]),
            )
        )
    return tuple(changes)


def _event_to_json(event: ConfigurationAuditEvent) -> str:
    payload = asdict(event)
    payload["event_type"] = event.event_type.value
    payload["occurred_at"] = event.occurred_at.isoformat()
    payload["approved_at"] = event.approved_at.isoformat() if event.approved_at else None
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)

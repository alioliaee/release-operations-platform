from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from components.configuration_management import (
    ActorIdentity,
    ChangePolicyError,
    ConfigurationApprovalWorkflow,
    ConfigurationChangePreview,
    ConfigurationChangeRecord,
    ConfigurationChangeResult,
    ConfigurationChangeService,
    ConfigurationConflictError,
    ConfigurationError,
    IdentityKind,
    SQLiteAuditSink,
    SQLiteConfigurationChangeStore,
    ServiceStoreClient,
    ServiceStoreSettings,
    WorkflowStateError,
)


class RuntimeConfigurationPortalError(RuntimeError):
    """Portal-facing validation/setup error for Runtime Configuration."""


class RuntimeConfigurationPortalService:
    """Operator-facing adapter around the configuration-management domain."""

    def __init__(
        self,
        *,
        base_url: str | None,
        token: str | None,
        environments: Mapping[str, int],
        platforms: tuple[str, ...],
        database_path: str | Path,
        auth_enabled: bool,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._token = (token or "").strip()
        self._environments = dict(environments)
        self._platforms = tuple(platforms)
        self._auth_enabled = auth_enabled
        self._store = SQLiteConfigurationChangeStore(database_path)
        self._client: ServiceStoreClient | None = None
        self._change_service: ConfigurationChangeService | None = None
        self._workflow: ConfigurationApprovalWorkflow | None = None

        if base_url and base_url.strip() and self._token and self._environments and self._platforms:
            settings = ServiceStoreSettings(
                base_url=base_url.strip(),
                environments=self._environments,
                platforms=self._platforms,
                timeout_seconds=timeout_seconds,
            )
            self._client = ServiceStoreClient(settings)
            self._change_service = ConfigurationChangeService(
                self._client,
                SQLiteAuditSink(database_path),
            )
            self._workflow = ConfigurationApprovalWorkflow(
                self._change_service,
                self._store,
            )

    @property
    def read_ready(self) -> bool:
        return self._client is not None and self._change_service is not None

    @property
    def write_ready(self) -> bool:
        return self.read_ready and self._auth_enabled and self._workflow is not None

    @property
    def platforms(self) -> tuple[str, ...]:
        return self._platforms

    @property
    def environments(self) -> tuple[str, ...]:
        return tuple(self._environments.keys())

    def current(self, *, platform: str, environment: str) -> dict[str, Any]:
        client = self._require_client()
        return client.fetch_configuration(
            platform=platform,
            environment=environment,
            token=self._token,
        )

    def current_json(self, *, platform: str, environment: str) -> str:
        return json.dumps(
            self.current(platform=platform, environment=environment),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )

    def preview(
        self,
        *,
        platform: str,
        environment: str,
        proposed_content: str,
    ) -> tuple[ConfigurationChangePreview, dict[str, Any]]:
        desired = parse_json_object(proposed_content)
        change_service = self._require_change_service()
        preview = change_service.preview_change(
            platform=platform,
            environment=environment,
            new_config=desired,
            token=self._token,
        )
        return preview, desired

    def create_request(
        self,
        *,
        platform: str,
        environment: str,
        actor_id: str,
        reason: str,
        proposed_content: str,
        preview_before_hash: str,
        preview_after_hash: str,
        release_id: str | None = None,
        emergency_change_id: str | None = None,
    ) -> ConfigurationChangeRecord:
        workflow = self._require_workflow()
        desired = parse_json_object(proposed_content)
        return workflow.create_request(
            platform=platform,
            environment=environment,
            requester=_human_actor(actor_id),
            reason=reason,
            new_config=desired,
            preview_before_hash=preview_before_hash,
            preview_after_hash=preview_after_hash,
            token=self._token,
            release_id=release_id,
            emergency_change_id=emergency_change_id,
        )

    def approve(
        self,
        request_id: str,
        *,
        actor_id: str,
        reference: str | None = None,
    ) -> ConfigurationChangeRecord:
        workflow = self._require_workflow()
        return workflow.approve(
            request_id,
            approver=_human_actor(actor_id),
            method="operations-portal",
            reference=(reference or "").strip() or None,
        )

    def apply(
        self,
        request_id: str,
        *,
        actor_id: str,
        proposed_content: str,
    ) -> ConfigurationChangeResult:
        workflow = self._require_workflow()
        record = workflow.get(request_id)
        if record.requester.actor_id != actor_id:
            raise RuntimeConfigurationPortalError(
                "Only the original requester may apply this change after approval."
            )
        desired = parse_json_object(proposed_content)
        return workflow.apply(
            request_id,
            new_config=desired,
            token=self._token,
        )

    def get(self, request_id: str) -> ConfigurationChangeRecord:
        return self._store.get(request_id)

    def recent(self, limit: int = 25) -> list[ConfigurationChangeRecord]:
        return self._store.recent(limit)

    def _require_client(self) -> ServiceStoreClient:
        if self._client is None:
            raise RuntimeConfigurationPortalError(
                "Runtime Configuration is not connected to ServiceStore."
            )
        return self._client

    def _require_change_service(self) -> ConfigurationChangeService:
        if self._change_service is None:
            raise RuntimeConfigurationPortalError(
                "Runtime Configuration is not connected to ServiceStore."
            )
        return self._change_service

    def _require_workflow(self) -> ConfigurationApprovalWorkflow:
        if not self._auth_enabled:
            raise RuntimeConfigurationPortalError(
                "Runtime configuration writes require authenticated Portal identity."
            )
        if self._workflow is None:
            raise RuntimeConfigurationPortalError(
                "Runtime Configuration write workflow is not configured."
            )
        return self._workflow


def parse_json_object(raw: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeConfigurationPortalError(
            f"Configuration is not valid JSON: line {exc.lineno}, column {exc.colno}."
        ) from exc
    if not isinstance(value, dict):
        raise RuntimeConfigurationPortalError(
            "Runtime configuration root must be a JSON object."
        )
    return value


def runtime_configuration_errors() -> tuple[type[BaseException], ...]:
    return (
        RuntimeConfigurationPortalError,
        ConfigurationError,
        ChangePolicyError,
        ConfigurationConflictError,
        WorkflowStateError,
        KeyError,
        ValueError,
    )


def _human_actor(actor_id: str) -> ActorIdentity:
    actor_id = actor_id.strip()
    if not actor_id:
        raise RuntimeConfigurationPortalError("Authenticated actor identity is required.")
    return ActorIdentity(
        actor_id=actor_id,
        display_name=actor_id,
        source="operations-portal",
        identity_kind=IdentityKind.HUMAN,
    )

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

from components.configuration_management import ServiceStoreClient, ServiceStoreSettings


@runtime_checkable
class RuntimeConfigurationProvider(Protocol):
    """Provider boundary for runtime configuration sources.

    Providers own upstream transport semantics only: read the current full
    document and write the desired full document. Approval, audit, diffing,
    concurrency checks and operator identity stay in the control-plane layer.
    """

    @property
    def name(self) -> str: ...

    @property
    def platforms(self) -> tuple[str, ...]: ...

    @property
    def environments(self) -> tuple[str, ...]: ...

    def read(self, *, platform: str, environment: str) -> dict[str, Any]: ...

    def write(
        self,
        *,
        platform: str,
        environment: str,
        config: Mapping[str, Any],
    ) -> None: ...


class ServiceStoreRuntimeProvider:
    """Adapter preserving the existing ServiceStore GET/value -> SET/full-config contract."""

    name = "ServiceStore"

    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        environments: Mapping[str, int],
        platforms: tuple[str, ...],
        timeout_seconds: float = 30.0,
        client: ServiceStoreClient | None = None,
    ) -> None:
        self._token = token.strip()
        self._environments = dict(environments)
        self._platforms = tuple(platforms)
        if not self._token:
            raise ValueError("ServiceStore token must not be empty")
        self._client = client or ServiceStoreClient(
            ServiceStoreSettings(
                base_url=base_url.strip(),
                environments=self._environments,
                platforms=self._platforms,
                timeout_seconds=timeout_seconds,
            )
        )

    @property
    def platforms(self) -> tuple[str, ...]:
        return self._platforms

    @property
    def environments(self) -> tuple[str, ...]:
        return tuple(self._environments.keys())

    def read(self, *, platform: str, environment: str) -> dict[str, Any]:
        # ServiceStoreClient intentionally extracts response['value'] and returns
        # the complete object. We keep that behavior unchanged.
        return self._client.fetch_configuration(
            platform=platform,
            environment=environment,
            token=self._token,
        )

    def write(
        self,
        *,
        platform: str,
        environment: str,
        config: Mapping[str, Any],
    ) -> None:
        # ServiceStore is not a PATCH API. The complete edited document is sent
        # back through its existing set endpoint.
        self._client.set_configuration(
            platform=platform,
            environment=environment,
            token=self._token,
            config=config,
        )

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from apps.operations_portal.services.runtime_configuration import RuntimeConfigurationPortalService
from apps.operations_portal.services.runtime_provider import ServiceStoreRuntimeProvider


class _FakeServiceStoreClient:
    def __init__(self) -> None:
        self.current = {"Feature": {"Enabled": True}, "Timeout": 30}
        self.writes: list[dict[str, Any]] = []

    def fetch_configuration(self, *, platform: str, environment: str, token: str) -> dict[str, Any]:
        self.last_read = (platform, environment, token)
        return dict(self.current)

    def set_configuration(
        self,
        *,
        platform: str,
        environment: str,
        token: str,
        config: Mapping[str, Any],
    ) -> None:
        self.last_write = (platform, environment, token)
        self.writes.append(dict(config))


class _MemoryProvider:
    name = "MemoryProvider"
    platforms = ("Coffer",)
    environments = ("Production",)

    def __init__(self) -> None:
        self.document = {"A": 1, "Nested": {"B": True}}

    def read(self, *, platform: str, environment: str) -> dict[str, Any]:
        return dict(self.document)

    def write(self, *, platform: str, environment: str, config: Mapping[str, Any]) -> None:
        self.document = dict(config)


class RuntimeProviderTests(unittest.TestCase):
    def test_servicestore_provider_preserves_full_document_semantics(self) -> None:
        client = _FakeServiceStoreClient()
        provider = ServiceStoreRuntimeProvider(
            base_url="https://example.invalid",
            token="token",
            environments={"Production": 3},
            platforms=("Coffer",),
            client=client,  # type: ignore[arg-type]
        )

        self.assertEqual(client.current, provider.read(platform="Coffer", environment="Production"))
        desired = {"Feature": {"Enabled": False}, "Timeout": 45, "NewKey": "value"}
        provider.write(platform="Coffer", environment="Production", config=desired)
        self.assertEqual([desired], client.writes)

    def test_control_plane_accepts_non_servicestore_provider(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = RuntimeConfigurationPortalService(
                base_url=None,
                token=None,
                environments={},
                platforms=(),
                database_path=Path(temp_dir) / "portal.db",
                auth_enabled=True,
                provider=_MemoryProvider(),
            )
            self.assertTrue(service.read_ready)
            self.assertEqual("MemoryProvider", service.provider_name)
            self.assertEqual(("Coffer",), service.platforms)
            preview, desired = service.preview(
                platform="Coffer",
                environment="Production",
                proposed_content='{"A": 2, "Nested": {"B": true}}',
            )
            self.assertEqual(2, desired["A"])
            self.assertEqual(1, len(preview.changes))


if __name__ == "__main__":
    unittest.main()

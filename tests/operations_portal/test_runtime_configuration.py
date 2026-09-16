from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from apps.operations_portal.services.runtime_configuration import (
    RuntimeConfigurationPortalError,
    RuntimeConfigurationPortalService,
    parse_json_object,
)


class RuntimeConfigurationPortalServiceTests(unittest.TestCase):
    def test_json_parser_requires_object_root(self) -> None:
        self.assertEqual({"feature": True}, parse_json_object('{"feature": true}'))
        with self.assertRaises(RuntimeConfigurationPortalError):
            parse_json_object('[1, 2, 3]')

    def test_service_can_boot_disconnected_and_keep_workflow_store_available(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = RuntimeConfigurationPortalService(
                base_url=None,
                token=None,
                environments={},
                platforms=(),
                database_path=Path(temp_dir) / "portal.db",
                auth_enabled=False,
            )
            self.assertFalse(service.read_ready)
            self.assertFalse(service.write_ready)
            self.assertEqual([], service.recent())
            with self.assertRaises(RuntimeConfigurationPortalError):
                service.current(platform="ios", environment="prod")


if __name__ == "__main__":
    unittest.main()

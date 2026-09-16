from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from components.configuration_management import (
    ActorIdentity,
    ConfigurationChangeRecord,
    ConfigurationChangeStatus,
    InMemoryConfigurationChangeStore,
    SQLiteConfigurationChangeStore,
)


def record(request_id: str, minute: int) -> ConfigurationChangeRecord:
    return ConfigurationChangeRecord(
        request_id=request_id,
        change_id=f"change-{request_id}",
        correlation_id=f"corr-{request_id}",
        platform="ios",
        environment="prod",
        release_id="REL-1",
        emergency_change_id=None,
        requester=ActorIdentity(actor_id="requester"),
        reason="test",
        before_hash="before",
        after_hash="after",
        changes=(),
        status=ConfigurationChangeStatus.PENDING_APPROVAL,
        requested_at=datetime(2026, 9, 16, 12, minute, tzinfo=timezone.utc),
    )


class RecentWorkflowTests(unittest.TestCase):
    def test_in_memory_recent_is_descending(self) -> None:
        store = InMemoryConfigurationChangeStore()
        store.create(record("one", 1))
        store.create(record("two", 2))
        self.assertEqual(["two", "one"], [item.request_id for item in store.recent(10)])

    def test_sqlite_recent_is_descending_and_limited(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = SQLiteConfigurationChangeStore(Path(temp_dir) / "audit.db")
            store.create(record("one", 1))
            store.create(record("two", 2))
            store.create(record("three", 3))
            self.assertEqual(
                ["three", "two"],
                [item.request_id for item in store.recent(2)],
            )


if __name__ == "__main__":
    unittest.main()

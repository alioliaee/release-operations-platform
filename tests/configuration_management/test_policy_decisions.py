import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from components.configuration_management.change_control import (
    ActorIdentity,
    ApprovalRecord,
    ChangePolicyError,
    ConfigurationChangeRequest,
    ConfigurationChangeService,
    IdentityKind,
    InMemoryAuditSink,
    SQLiteAuditSink,
    canonical_json_hash,
)


class FakeClient:
    def __init__(self, current):
        self.current = dict(current)
        self.set_calls = []

    def fetch_configuration(self, **kwargs):
        return dict(self.current)

    def set_configuration(self, **kwargs):
        self.set_calls.append(kwargs)
        self.current = dict(kwargs["config"])


def identity(actor_id, kind=IdentityKind.HUMAN):
    return ActorIdentity(actor_id=actor_id, identity_kind=kind)


def approved(approver):
    return ApprovalRecord(
        approver=approver,
        approved_at=datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc),
        approved_after_hash=canonical_json_hash({"feature": True}),
    )


def prod_request(*, requester=None, approver=None, release_id="rel-1", emergency_id=None):
    requester = requester or identity("alice")
    approver = approver or identity("bob")
    return ConfigurationChangeRequest(
        platform="ios",
        environment="prod",
        actor=requester,
        new_config={"feature": True},
        reason="Configuration change",
        release_id=release_id,
        emergency_change_id=emergency_id,
        approval=approved(approver),
        expected_current_hash=canonical_json_hash({"feature": False}),
    )


class AcceptedPolicyTests(unittest.TestCase):
    def test_production_requester_cannot_be_service_identity(self):
        service = ConfigurationChangeService(FakeClient({"feature": False}), InMemoryAuditSink())
        with self.assertRaises(ChangePolicyError):
            service.apply_change(
                prod_request(requester=identity("pipeline", IdentityKind.SERVICE)),
                token="token",
            )

    def test_production_approver_cannot_be_service_identity(self):
        service = ConfigurationChangeService(FakeClient({"feature": False}), InMemoryAuditSink())
        with self.assertRaises(ChangePolicyError):
            service.apply_change(
                prod_request(approver=identity("approval-bot", IdentityKind.SERVICE)),
                token="token",
            )

    def test_emergency_production_change_without_release_is_allowed(self):
        service = ConfigurationChangeService(FakeClient({"feature": False}), InMemoryAuditSink())
        result = service.apply_change(
            prod_request(release_id=None, emergency_id="INC-2026-00123"),
            token="token",
        )
        self.assertTrue(result.applied)
        self.assertIsNone(result.release_id)
        self.assertEqual("INC-2026-00123", result.emergency_change_id)

    def test_emergency_reference_is_persisted_in_audit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "audit.db"
            service = ConfigurationChangeService(
                FakeClient({"feature": False}),
                SQLiteAuditSink(path),
            )
            service.apply_change(
                prod_request(release_id=None, emergency_id="INC-2026-00999"),
                token="token",
            )
            with sqlite3.connect(path) as conn:
                release_id, emergency_id = conn.execute(
                    "SELECT release_id, emergency_change_id "
                    "FROM configuration_audit_events ORDER BY rowid DESC LIMIT 1"
                ).fetchone()
            self.assertEqual("", release_id)
            self.assertEqual("INC-2026-00999", emergency_id)


if __name__ == "__main__":
    unittest.main()

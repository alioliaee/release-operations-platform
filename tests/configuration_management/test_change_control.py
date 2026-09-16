import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from components.configuration_management.change_control import (
    REDACTED,
    ActorIdentity,
    ApprovalRecord,
    AuditEventType,
    ChangePolicyError,
    ConfigurationChangeRequest,
    ConfigurationChangeService,
    ConfigurationConflictError,
    InMemoryAuditSink,
    SQLiteAuditSink,
    build_field_changes,
    canonical_json_hash,
)


class FakeClient:
    def __init__(self, current, set_error=None):
        self.current = current
        self.set_error = set_error
        self.set_calls = []

    def fetch_configuration(self, **kwargs):
        return dict(self.current)

    def set_configuration(self, **kwargs):
        self.set_calls.append(kwargs)
        if self.set_error:
            raise self.set_error
        self.current = dict(kwargs["config"])


def actor(actor_id="requester"):
    return ActorIdentity(actor_id=actor_id, display_name=actor_id.title())


def approval(approver_id="approver"):
    return ApprovalRecord(
        approver=actor(approver_id),
        approved_at=datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc),
        reference="approval-123",
        approved_after_hash=canonical_json_hash({"feature": True}),
    )


def request(**overrides):
    data = dict(
        platform="ios",
        environment="prod",
        release_id="rel-2026.09.16.1",
        actor=actor(),
        approval=approval(),
        reason="Release configuration update",
        new_config={"feature": True},
        expected_current_hash=canonical_json_hash({"feature": False}),
    )
    data.update(overrides)
    return ConfigurationChangeRequest(**data)


class ChangeControlTests(unittest.TestCase):
    def test_production_requires_approval(self):
        service = ConfigurationChangeService(FakeClient({}), InMemoryAuditSink())
        with self.assertRaises(ChangePolicyError):
            service.apply_change(request(approval=None), token="token")

    def test_production_disallows_self_approval(self):
        service = ConfigurationChangeService(FakeClient({}), InMemoryAuditSink())
        with self.assertRaises(ChangePolicyError):
            service.apply_change(request(approval=approval("requester")), token="token")

    def test_release_id_is_required(self):
        service = ConfigurationChangeService(FakeClient({}), InMemoryAuditSink())
        with self.assertRaises(ChangePolicyError):
            service.apply_change(request(release_id=""), token="token")

    def test_success_writes_validated_then_applied(self):
        sink = InMemoryAuditSink()
        client = FakeClient({"feature": False})
        service = ConfigurationChangeService(client, sink)

        result = service.apply_change(request(), token="token")

        self.assertTrue(result.applied)
        self.assertEqual(1, len(client.set_calls))
        self.assertEqual(
            [AuditEventType.VALIDATED, AuditEventType.APPLIED],
            [event.event_type for event in sink.events],
        )
        self.assertEqual("rel-2026.09.16.1", sink.events[-1].release_id)
        self.assertEqual("requester", sink.events[-1].actor_id)
        self.assertEqual("approver", sink.events[-1].approver_id)
        self.assertEqual("feature", sink.events[-1].changes[0].path)
        self.assertFalse(sink.events[-1].changes[0].old_value)
        self.assertTrue(sink.events[-1].changes[0].new_value)

    def test_noop_is_audited_without_write(self):
        sink = InMemoryAuditSink()
        client = FakeClient({"feature": True})
        service = ConfigurationChangeService(client, sink)

        result = service.apply_change(
            request(expected_current_hash=canonical_json_hash({"feature": True})),
            token="token",
        )

        self.assertFalse(result.applied)
        self.assertEqual([], client.set_calls)
        self.assertEqual(
            [AuditEventType.NO_CHANGE],
            [event.event_type for event in sink.events],
        )

    def test_write_failure_is_audited(self):
        sink = InMemoryAuditSink()
        client = FakeClient(
            {"feature": False},
            set_error=RuntimeError("upstream failed"),
        )
        service = ConfigurationChangeService(client, sink)

        with self.assertRaises(RuntimeError):
            service.apply_change(request(), token="token")

        self.assertEqual(
            [AuditEventType.VALIDATED, AuditEventType.FAILED],
            [event.event_type for event in sink.events],
        )
        self.assertIn("upstream failed", sink.events[-1].error)

    def test_stale_baseline_is_rejected(self):
        sink = InMemoryAuditSink()
        client = FakeClient({"feature": False})
        service = ConfigurationChangeService(client, sink)

        with self.assertRaises(ConfigurationConflictError):
            service.apply_change(
                request(
                    expected_current_hash=canonical_json_hash(
                        {"feature": "old"}
                    )
                ),
                token="token",
            )

        self.assertEqual([], client.set_calls)
        self.assertEqual(AuditEventType.REJECTED, sink.events[-1].event_type)

    def test_preview_returns_baseline_and_desired_hashes(self):
        service = ConfigurationChangeService(
            FakeClient({"feature": False}),
            InMemoryAuditSink(),
        )
        preview = service.preview_change(
            platform="ios",
            environment="prod",
            new_config={"feature": True},
            token="token",
        )
        self.assertEqual(
            canonical_json_hash({"feature": False}),
            preview.before_hash,
        )
        self.assertEqual(
            canonical_json_hash({"feature": True}),
            preview.after_hash,
        )
        self.assertEqual("feature", preview.changes[0].path)

    def test_production_requires_preview_baseline_hash(self):
        service = ConfigurationChangeService(
            FakeClient({"feature": False}),
            InMemoryAuditSink(),
        )
        with self.assertRaises(ChangePolicyError):
            service.apply_change(
                request(expected_current_hash=None),
                token="token",
            )

    def test_approval_must_match_desired_config_hash(self):
        bad_approval = ApprovalRecord(
            approver=actor("approver"),
            approved_at=datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc),
            approved_after_hash=canonical_json_hash({"feature": "different"}),
        )
        service = ConfigurationChangeService(
            FakeClient({"feature": False}),
            InMemoryAuditSink(),
        )
        with self.assertRaises(ChangePolicyError):
            service.apply_change(request(approval=bad_approval), token="token")

    def test_sensitive_values_are_redacted(self):
        changes = build_field_changes(
            {"Database": {"Password": "old-secret"}, "Feature": False},
            {"Database": {"Password": "new-secret"}, "Feature": True},
        )
        by_path = {change.path: change for change in changes}

        self.assertEqual(REDACTED, by_path["Database.Password"].old_value)
        self.assertEqual(REDACTED, by_path["Database.Password"].new_value)
        self.assertEqual(False, by_path["Feature"].old_value)
        self.assertEqual(True, by_path["Feature"].new_value)

    def test_sqlite_sink_persists_release_correlated_event(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "audit.db"
            sink = SQLiteAuditSink(path)
            client = FakeClient({"feature": False})
            service = ConfigurationChangeService(client, sink)
            result = service.apply_change(request(), token="token")

            with sqlite3.connect(path) as conn:
                rows = conn.execute(
                    "SELECT event_type, release_id, payload_json "
                    "FROM configuration_audit_events ORDER BY rowid"
                ).fetchall()

            self.assertEqual(
                ["VALIDATED", "APPLIED"],
                [row[0] for row in rows],
            )
            self.assertEqual("rel-2026.09.16.1", rows[-1][1])
            payload = json.loads(rows[-1][2])
            self.assertEqual(result.change_id, payload["change_id"])
            self.assertEqual("approver", payload["approver_id"])
            self.assertEqual(
                canonical_json_hash({"feature": True}),
                payload["approved_after_hash"],
            )


if __name__ == "__main__":
    unittest.main()

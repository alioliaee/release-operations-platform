import sqlite3
import tempfile
import unittest
from pathlib import Path

from components.configuration_management.change_control import (
    ActorIdentity,
    ChangePolicyError,
    ConfigurationChangeService,
    ConfigurationConflictError,
    IdentityKind,
    InMemoryAuditSink,
    canonical_json_hash,
)
from components.configuration_management.workflow import (
    ConfigurationApprovalWorkflow,
    ConfigurationChangeStatus,
    InMemoryConfigurationChangeStore,
    SQLiteConfigurationChangeStore,
    WorkflowStateError,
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


def human(actor_id):
    return ActorIdentity(actor_id=actor_id, display_name=actor_id.title())


def service_identity(actor_id):
    return ActorIdentity(
        actor_id=actor_id,
        display_name=actor_id,
        identity_kind=IdentityKind.SERVICE,
    )


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient({"feature": False})
        self.audit = InMemoryAuditSink()
        self.service = ConfigurationChangeService(self.client, self.audit)
        self.store = InMemoryConfigurationChangeStore()
        self.workflow = ConfigurationApprovalWorkflow(self.service, self.store)
        self.before_hash = canonical_json_hash({"feature": False})
        self.after_hash = canonical_json_hash({"feature": True})

    def create_prod_request(self, **overrides):
        data = dict(
            platform="ios",
            environment="prod",
            requester=human("alice"),
            reason="Production config change",
            new_config={"feature": True},
            preview_before_hash=self.before_hash,
            preview_after_hash=self.after_hash,
            token="token",
            release_id="rel-42",
        )
        data.update(overrides)
        return self.workflow.create_request(**data)

    def test_production_request_is_pending_approval(self):
        record = self.create_prod_request()
        self.assertEqual(ConfigurationChangeStatus.PENDING_APPROVAL, record.status)
        self.assertIsNone(record.approval)

    def test_production_requester_must_be_human(self):
        with self.assertRaises(ChangePolicyError):
            self.create_prod_request(requester=service_identity("pipeline"))

    def test_production_approval_requires_second_human(self):
        record = self.create_prod_request()
        with self.assertRaises(ChangePolicyError):
            self.workflow.approve(record.request_id, approver=human("alice"))
        with self.assertRaises(ChangePolicyError):
            self.workflow.approve(
                record.request_id,
                approver=service_identity("approval-bot"),
            )

    def test_production_can_be_approved_then_applied(self):
        record = self.create_prod_request()
        approved = self.workflow.approve(
            record.request_id,
            approver=human("bob"),
            reference="WEPOD-MSG-123",
        )
        self.assertEqual(ConfigurationChangeStatus.APPROVED, approved.status)
        self.assertEqual(self.after_hash, approved.approval.approved_after_hash)

        result = self.workflow.apply(
            record.request_id,
            new_config={"feature": True},
            token="token",
        )
        self.assertTrue(result.applied)
        self.assertEqual(
            ConfigurationChangeStatus.COMPLETED,
            self.workflow.get(record.request_id).status,
        )
        self.assertEqual({"feature": True}, self.client.current)

    def test_production_cannot_apply_before_approval(self):
        record = self.create_prod_request()
        with self.assertRaises(WorkflowStateError):
            self.workflow.apply(
                record.request_id,
                new_config={"feature": True},
                token="token",
            )

    def test_apply_config_must_match_approved_hash(self):
        record = self.create_prod_request()
        self.workflow.approve(record.request_id, approver=human("bob"))
        with self.assertRaises(ChangePolicyError):
            self.workflow.apply(
                record.request_id,
                new_config={"feature": "tampered"},
                token="token",
            )
        self.assertEqual([], self.client.set_calls)

    def test_request_rejects_stale_preview(self):
        self.client.current = {"feature": "changed-after-preview"}
        with self.assertRaises(ConfigurationConflictError):
            self.create_prod_request()

    def test_emergency_production_change_without_release_uses_same_four_eyes_flow(self):
        record = self.create_prod_request(
            release_id=None,
            emergency_change_id="INC-777",
            reason="Emergency hot configuration fix",
        )
        self.assertEqual("INC-777", record.emergency_change_id)
        self.assertEqual(ConfigurationChangeStatus.PENDING_APPROVAL, record.status)
        self.workflow.approve(record.request_id, approver=human("bob"))
        result = self.workflow.apply(
            record.request_id,
            new_config={"feature": True},
            token="token",
        )
        self.assertIsNone(result.release_id)
        self.assertEqual("INC-777", result.emergency_change_id)

    def test_non_production_request_is_ready_without_approval(self):
        client = FakeClient({"feature": False})
        service = ConfigurationChangeService(client, InMemoryAuditSink())
        workflow = ConfigurationApprovalWorkflow(
            service,
            InMemoryConfigurationChangeStore(),
        )
        record = workflow.create_request(
            platform="ios",
            environment="staging",
            requester=service_identity("pipeline"),
            reason="Staging validation",
            new_config={"feature": True},
            preview_before_hash=self.before_hash,
            preview_after_hash=self.after_hash,
            token="token",
            release_id="rel-42",
        )
        self.assertEqual(ConfigurationChangeStatus.READY, record.status)
        result = workflow.apply(
            record.request_id,
            new_config={"feature": True},
            token="token",
        )
        self.assertTrue(result.applied)

    def test_sqlite_store_does_not_persist_desired_config_or_token(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "workflow.db"
            store = SQLiteConfigurationChangeStore(path)
            workflow = ConfigurationApprovalWorkflow(self.service, store)
            record = workflow.create_request(
                platform="ios",
                environment="prod",
                requester=human("alice"),
                reason="Sensitive change",
                new_config={"Database": {"Password": "super-secret"}},
                preview_before_hash=canonical_json_hash({"feature": False}),
                preview_after_hash=canonical_json_hash(
                    {"Database": {"Password": "super-secret"}}
                ),
                token="runtime-token",
                emergency_change_id="INC-888",
            )
            with sqlite3.connect(path) as conn:
                payload = conn.execute(
                    "SELECT payload_json FROM configuration_change_requests WHERE request_id = ?",
                    (record.request_id,),
                ).fetchone()[0]
            self.assertNotIn("super-secret", payload)
            self.assertNotIn("runtime-token", payload)
            self.assertIn("***REDACTED***", payload)


if __name__ == "__main__":
    unittest.main()

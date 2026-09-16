# Configuration Management

UI-independent configuration-management capability extracted from the legacy ServiceStore Tkinter editor and promoted into the Release & Operations Platform.

## Scope

- ServiceStore Configuration API client.
- Structural JSON diff with array/list support.
- Preview-before-apply using canonical SHA-256 hashes.
- Change references using either `release_id` or `emergency_change_id`.
- Production four-eyes enforcement with two distinct human identities.
- Approval binding to the exact reviewed desired-config hash.
- Optimistic baseline checking to reject stale edits.
- Append-only audit events with redacted old/new values.
- Durable SQLite audit and workflow metadata adapters behind abstractions.
- Stateful `Preview -> Request -> Approve -> Apply` orchestration.
- No persistence of ServiceStore tokens or raw desired configuration in workflow storage.

## Production policy

`prod` and `production` are protected by default.

A Production change must:

1. have a release reference or an emergency-change reference;
2. be requested by a human identity;
3. be approved by a second, different human identity;
4. carry the baseline hash from preview;
5. carry an approval bound to the exact desired `after_hash`;
6. still match both hashes when apply executes.

Service identities cannot replace either human in the Production four-eyes pair.

## Non-release changes

Configuration may change without a release when it carries an `emergency_change_id`. The same Production four-eyes, preview-hash and approval-hash rules still apply.

This means an emergency configuration change is auditable but does not require a fake release to be created.

## Workflow storage

The approval workflow deliberately does **not** persist the raw desired config or ServiceStore token. It stores metadata, hashes and the redacted diff only. The desired config must be resubmitted at apply time and its SHA-256 must still match the reviewed/approved hash.

This avoids turning the workflow database into a second configuration-secret store.

## Main modules

- `servicestore.py` — existing ServiceStore API boundary and structural diff helpers.
- `change_control.py` — policy, actor/approval model, hash integrity, redaction and audit.
- `workflow.py` — durable approval workflow state machine and metadata store.

The legacy desktop application remains a reference for operator UX only. The authenticated Operations Portal / Control Plane should use this component for state-changing configuration workflows.

The Internal Messenger/WSS integration is read-only in Phase 1. A future Messenger approval adapter may reuse this component only after the separate ADR/security review required by ADR-005.

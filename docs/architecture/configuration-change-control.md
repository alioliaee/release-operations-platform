# Configuration Change Control

Status: Policy baseline accepted — 2026-09-16

## Purpose

Configuration writes must not behave like anonymous direct API calls. Every mutation is an auditable change correlated to either a release or an emergency change reference.

## Accepted organization policy

Two previously open decisions are now fixed:

1. **Production uses strict four-eyes approval.** The requester and approver must be two different human identities. A service identity cannot replace either human in the Production approval pair.
2. **Configuration may change without a release.** A non-release change must carry an `emergency_change_id` and remains subject to the same Production approval and hash-integrity rules.

The implementation keeps policy objects configurable for testability and future environment-specific extension, but the Control Plane composition root must configure Production according to these accepted rules.

## Required change context

A configuration change carries:

- unique `change_id` and `correlation_id`;
- platform and environment;
- authenticated requester identity and identity kind;
- reason for the change;
- desired configuration at preview/apply boundaries;
- at least one auditable change reference: `release_id` or `emergency_change_id`;
- approval metadata where policy requires it;
- expected current/baseline hash where policy requires it.

The ServiceStore access token is runtime credential material and is deliberately excluded from domain/audit/workflow persistence.

## Production flow

```text
Desired configuration
        |
        v
PREVIEW
        |
        +--> fetch current ServiceStore config
        +--> before_hash
        +--> after_hash
        +--> redacted field-level diff
        |
        v
CREATE CHANGE REQUEST
        |
        +--> verify preview is still current
        +--> persist metadata + hashes + redacted diff only
        +--> state = PENDING_APPROVAL
        |
        v
SECOND HUMAN APPROVES
        |
        +--> approver != requester
        +--> both identities are HUMAN
        +--> approval bound server-side to after_hash
        +--> state = APPROVED
        |
        v
APPLY
        |
        +--> resubmit desired config
        +--> desired hash must still equal approved after_hash
        +--> current upstream hash must still equal before_hash
        +--> append VALIDATED
        +--> ServiceStore SET
        +--> append APPLIED / FAILED
        +--> state = COMPLETED on success
```

This provides independent protection against stale edits and approval reuse for a different payload.

## Emergency / non-release changes

A Production change may omit `release_id` when it supplies an `emergency_change_id`, for example `INC-2026-00123`.

Emergency status does **not** bypass safeguards. It still requires:

- a human requester;
- a different human approver;
- Preview baseline hash;
- approval bound to the exact desired config hash;
- baseline/hash revalidation at Apply;
- complete audit events.

No fake release needs to be created solely to modify configuration.

## Workflow persistence

`ConfigurationApprovalWorkflow` stores only:

- request/change/correlation IDs;
- release/emergency references;
- requester/approver metadata;
- state;
- timestamps;
- before/after hashes;
- redacted diff.

Raw desired configuration and ServiceStore credentials are not persisted. The desired configuration is resubmitted at Apply and verified against the reviewed/approved `after_hash`.

Initial adapters are:

- `InMemoryConfigurationChangeStore` for tests;
- `SQLiteConfigurationChangeStore` as the durable baseline.

The Control Plane can later replace SQLite with the shared Event/Workflow Store without changing the domain contract.

## Audit contract

Append-only audit events include:

- event/change/correlation IDs;
- event type and timestamp;
- release ID and/or emergency change ID;
- environment/platform;
- requester identity/source/kind;
- approver identity/kind, method, reference and approval timestamp;
- approval-bound desired hash;
- reason;
- before/after SHA-256 hashes;
- redacted field-level changes;
- structured failure text when applicable.

Complete configuration snapshots are intentionally not copied into audit records.

## Identity trust boundary

Requester and approver identity must be derived from authenticated Control Plane / Operations Portal identity. Clients must not be allowed to claim arbitrary trusted identities or choose `approved_after_hash` themselves.

The Internal Messenger/WSS integration remains **read-only in Phase 1** under ADR-005. It may carry notifications and authorized read queries, but it is not currently an approval source and must not trigger Apply.

If state-changing Messenger approval is introduced later, it requires the separate ADR/security review already mandated by ADR-005. Only then may a trusted Messenger adapter transport explicit human approval while the Control Plane remains responsible for identity resolution, authorization, replay protection, loading the stored request, and binding approval to its stored `after_hash`.

## API boundary

The framework-neutral HTTP contract is documented in `docs/architecture/configuration-management-api-v1.md` and maps to:

1. Preview
2. Create change/request approval
3. Approve
4. Apply

Phase 1 exposes this state-changing contract through authenticated Control Plane/Operations Portal boundaries. Messenger uses read-only/query/notification tools until a separate state-changing Messenger ADR is accepted.

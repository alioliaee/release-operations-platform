# Configuration Management API Contract v1

Status: implementation contract for the authenticated Operations Portal / Control Plane API.

The HTTP framework is intentionally not fixed here. The contract maps directly to `ConfigurationApprovalWorkflow` so FastAPI, .NET, or another Control Plane host can expose the same behavior without changing domain logic.

The Internal Messenger/WSS Phase 1 integration remains read-only under ADR-005. This document does not authorize a state-changing Messenger adapter. Such an adapter requires the separate ADR/security review already defined for Messenger approval.

## Trust boundary

The API must derive requester/approver identity from the authenticated Control Plane session/identity context. Clients must not submit a trusted `actor_id`, `approver_id`, `identity_kind`, `approved_after_hash`, or ServiceStore credential.

The ServiceStore credential is resolved server-side.

A future trusted Messenger approval transport, if separately approved, must terminate into this same server-side trust boundary rather than trusting model-generated/user-supplied identity fields.

## 1. Preview

`POST /api/v1/configuration-changes/preview`

Request:

```json
{
  "platform": "ios",
  "environment": "prod",
  "newConfig": {}
}
```

Response:

```json
{
  "beforeHash": "sha256...",
  "afterHash": "sha256...",
  "changes": [
    {
      "path": "Feature.Enabled",
      "operation": "modified",
      "oldValue": false,
      "newValue": true
    }
  ]
}
```

Sensitive values in `changes` are redacted.

## 2. Create change / request approval

`POST /api/v1/configuration-changes`

Request:

```json
{
  "platform": "ios",
  "environment": "prod",
  "releaseId": "rel-2026.09.16.1",
  "emergencyChangeId": null,
  "reason": "Release configuration update",
  "previewBeforeHash": "sha256...",
  "previewAfterHash": "sha256...",
  "newConfig": {}
}
```

At least one of `releaseId` or `emergencyChangeId` must be present. A non-release change uses `emergencyChangeId`.

The server recomputes Preview before storing the request. If the current baseline or desired hash no longer matches the submitted preview hashes, creation fails.

Production response status is `PENDING_APPROVAL`. Non-production may be `READY`.

The workflow store persists only hashes, metadata and redacted diff; `newConfig` is not persisted.

## 3. Approve

`POST /api/v1/configuration-changes/{requestId}/approve`

Request:

```json
{
  "reference": "PORTAL-APPROVAL-123",
  "method": "operations-portal"
}
```

The approver is derived from authentication. For Production the approver must be a human and must differ from the requester. The server binds the approval to the stored `afterHash`; the client cannot choose the approval hash.

Response status becomes `APPROVED`.

## 4. Apply

`POST /api/v1/configuration-changes/{requestId}/apply`

Request:

```json
{
  "newConfig": {}
}
```

The raw config is resubmitted because it was intentionally not persisted by the workflow store.

Before write, the server verifies:

1. request state permits apply;
2. submitted config hash equals the reviewed/approved `afterHash`;
3. current ServiceStore config hash still equals `beforeHash`;
4. Production approval is bound to the same `afterHash`;
5. Production requester and approver are two different humans.

On success the workflow becomes `COMPLETED` and the append-only audit receives `VALIDATED` + `APPLIED`. Upstream write failure produces `FAILED`; stale baseline produces `REJECTED`.

## Recommended HTTP outcomes

- `200` — preview/read or successful no-op/apply.
- `201` — change request created.
- `409` — stale preview/baseline, hash mismatch, or invalid state transition.
- `422` — policy violation or malformed change reference.
- `401/403` — authentication/authorization failure at the Control Plane boundary.
- `502/503` — upstream ServiceStore transport/protocol failure.

## Emergency change example

A Production change without a release uses:

```json
{
  "releaseId": null,
  "emergencyChangeId": "INC-2026-00123"
}
```

It still follows Preview -> Request -> second-human Approval -> Apply and remains fully auditable.

## Messenger Phase 1 note

Messenger may surface the preview/status/history and deliver notifications through authorized read-only tools. It must not call the Approve or Apply endpoints in Phase 1.

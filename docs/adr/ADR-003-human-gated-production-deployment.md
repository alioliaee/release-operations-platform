# ADR-003: Production Deployment Remains Human-Gated in Phase 1

## Status

Accepted for Phase 1 project design. Organizational implementation approvals remain required where applicable.

## Date

2026-09-12

## Context

Production is isolated and currently administered through VDI and approved in-zone access. Existing automation is incomplete: the current Jenkins pipeline may call a Deployment Agent synchronously, but Production deployment through that path is already constrained and does not provide the required durable job lifecycle, progress, timeout, audit and rollback semantics.

The target platform introduces a deterministic Production Controller inside the Production zone. The question is whether a connected-zone system or AI Agent should be allowed to trigger Production deployment remotely in Phase 1.

## Decision

Production deployment remains locally human-approved in Phase 1.

Flow:

```text
Signed release arrives
  → Production Controller validates
  → state becomes READY
  → operator reviews evidence through VDI/local Production UI
  → operator Approves or Rejects
  → Production Controller executes deterministic deployment plan
  → health verification
  → success or rollback
  → audit + telemetry event
```

Approval must record at minimum:

- operator identity;
- releaseId/version;
- timestamp;
- validation result/evidence;
- action: approve or reject.

A connected-zone Control Plane or AI Agent may recommend an action, but cannot execute the Production deployment in Phase 1.

## Alternatives Considered

### Fully automatic Production deployment after FTP validation

Rejected for Phase 1 because the platform is new and rollback/audit/security controls must be proven first.

### Remote approval/execute command from the connected Control Plane

Deferred. A signed deployment-intent mechanism may be evaluated in a later phase after Security review.

### Continue manual RDP/SSH deployment without a Controller

Rejected because it preserves non-repeatable execution and weak release-state visibility.

## Consequences

### Positive

- Production authorization remains inside the isolated zone.
- No externally exposed deploy/restart endpoint is required.
- Operators gain deterministic execution without losing approval control.
- Auditability is improved.

### Negative / Trade-offs

- A human is still required for Production release start.
- Remote hands-off deployment is deferred.
- Local UI/approval workflow must be implemented.

## Security Impact

- Human approval uses the operator's authenticated personal account.
- Machine execution uses scoped service identities, not the operator credential.
- Approval does not grant arbitrary shell access; it authorizes a specific validated release plan.

## Operational Impact

The Controller must support asynchronous jobs, explicit states, progress, timeouts, health checks and rollback so the operator does not need to hold an interactive session open for the deployment duration.

Phase 1 deployment targets are Linux application hosts. The Windows Gateway is not a Phase 1 deployment target and WinRM availability is therefore not a Phase 1 blocker.

## Validation / Exit Criteria

- [ ] A validated release cannot start before approval.
- [ ] Approval identity/time/releaseId are auditable.
- [ ] Approval authorizes only the selected release and plan.
- [ ] Operator session loss does not corrupt a running deployment.
- [ ] Failed health check enters deterministic failure/rollback flow.
- [ ] Rollback restores the previous known-good version in Beta/UAT testing.

## Related Components

- `prod-automation-01`
- Production local UI
- Deployment Executor
- Audit Store

## Related ADRs

- ADR-002
- ADR-004

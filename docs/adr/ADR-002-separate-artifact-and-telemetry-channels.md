# ADR-002: Artifact Transfer and Telemetry Use Separate Channels

## Status

Proposed — pending organizational review.

## Date

2026-09-12

## Context

Production is isolated from the connected Engineering zone. Release artifacts currently cross the boundary through a two-stage FTP path: Non-Production FTP landing, asynchronous transfer job, and Production FTP landing.

Observed behavior shows Production-side files may become visible before their copy is complete. Therefore FTP provides transport only; it does not provide atomic delivery or trust.

Production also has an internal HTTPS path through split DNS for `api-dev.wepod.ir`, resolving internally to `10.20.19.49`, where HTTPS reaches the IIS/Gateway path.

The architecture needs both artifact delivery into Production and deployment/status visibility back toward the management plane without turning either mechanism into a general remote-execution tunnel.

## Decision

Use two logically independent channels:

### Channel A — Artifact Channel

```text
GitLab Release Runner
  → Non-Prod FTP landing
  → asynchronous transfer job
  → Production FTP landing
  → Production Controller quarantine/validation
```

The Production Controller is the authority for release readiness. File existence is not readiness.

Required checks before a release can become `READY`:

- expected filename;
- expected size;
- size stability across polls;
- SHA-256 match;
- manifest validation;
- signature validation;
- releaseId/environment/replay checks.

### Channel B — Telemetry Channel

```text
Production Controller
  → narrow authenticated HTTPS event route
  → Event Receiver / Control Plane
```

This channel carries sanitized status/events only. It must not expose arbitrary deployment commands, shell, SQL, restart or generic execution endpoints.

## Alternatives Considered

### Use FTP for both artifacts and status

Rejected because the flow is effectively one-way, delayed and unsuitable for interactive status/event delivery.

### Expose a generic Production command API through `api-dev.wepod.ir`

Rejected because it would create an unnecessary remote-control surface across the trust boundary.

### Let CI call the Production Deployment Agent directly

Rejected because it couples CI availability and credentials to Production execution and recreates the current synchronous deployment problem.

## Consequences

### Positive

- Artifact delivery remains compatible with the existing isolation model.
- Production independently validates trust and completion.
- Status can be observed without opening a generic inbound execution channel.
- Artifact and telemetry failures are isolated from one another.

### Negative / Trade-offs

- Two protocols/components must be operated and monitored.
- Event receiver authentication and retry semantics must be implemented.
- FTP partial-file behavior requires explicit readiness logic.

## Security Impact

- FTP content is untrusted until cryptographic validation succeeds.
- Telemetry payloads are allow-listed and sanitized.
- Event authentication should use mTLS or signed requests with timestamp/nonce/replay protection.
- No Production secret is embedded in the release bundle.

## Operational Impact

Production Controller must persist outbound events locally when the telemetry route is unavailable and retry later without blocking deployments.

## Validation / Exit Criteria

- [ ] Partial FTP copy cannot transition a release to `READY`.
- [ ] Corrupt/tampered bundle is rejected.
- [ ] Replay of an accepted release is rejected.
- [ ] Production can send an authenticated event through the approved HTTPS route.
- [ ] Relay outage does not block deployment execution.
- [ ] Events are delivered after connectivity recovers.

## Related Components

- `gitlab-runner-release-01`
- Production FTP landing
- `prod-automation-01`
- Event Receiver
- `devops-control-01`

## Related ADRs

- ADR-001
- ADR-003
- ADR-004

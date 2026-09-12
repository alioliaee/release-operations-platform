# Environment & Trust Boundary Baseline

This document describes logical environments and trust boundaries. Keep it intentionally free of secrets. Sensitive production topology details should be abstracted unless they are required for an approved design review.

## 1. Engineering / Connected Zone

### Developer Workstation

Direct access currently available to:

- GitLab
- Jira
- Jenkins
- FTP
- Internet

Direct Production access:

- Not available.

Operational access:

- Production is reached through VDI and approved in-zone management paths.

### GitLab

Current role:

- Source control.

Target role:

- Source control.
- Merge requests and tags.
- CI build/test.
- Configuration quality gate.
- Release-note generation.
- Release packaging.
- Release signing.
- FTP publication.

### Jenkins

Current role:

- Legacy/current CI and release orchestration.

Target state:

- Transitional only.
- Deprecate after GitLab CI passes defined equivalence and operational gates.

### Jira

Current role:

- Organizational work tracking.

Target platform usage:

- Read-only release/work context where useful.
- Not a Production runtime dependency.

## 2. Production / Isolated Zone

Characteristics:

- No general Internet access.
- Direct Engineering-to-Production access is not available.
- Human access occurs through VDI.
- Production can access its operational dependencies such as database, Redis, RabbitMQ and Elastic.

### VDI

Role:

- Human administrative entry point into the isolated environment.

### Beta Linux Host

Known management path:

- SSH from an approved Production-side context.

Target usage:

- Deployment validation before Production rollout.
- Early target for the refactored Deployment Executor.

### Windows Microservice Gateway Host

Known management path:

- RDP from the Production/VDI context.

Target automation consideration:

- Prefer a restricted automation interface such as WinRM/PowerShell Remoting or a local executor over GUI-driven RDP automation.

### Operational Services

The Production zone includes access to:

- Oracle Database
- Redis
- RabbitMQ
- Elastic

Initial automation principle:

- Diagnostics/read checks first.
- No arbitrary AI-issued SQL, shell commands, or infrastructure mutations.

## 3. Cross-Zone Artifact Boundary

### Engineering → Production

Transport:

- Existing one-way FTP.

Current capability:

- Files can be sent into Production.
- Reverse file transfer is not the normal path.

Target design:

- GitLab CI creates a signed Release Bundle.
- FTP transfers the bundle to a Production landing area.
- The Production Controller treats the incoming bundle as untrusted until validation succeeds.

Target Release Bundle contents:

```text
release-<id>/
├── manifest.json
├── deployment-plan.json
├── checksums.sha256
├── signature.sig
├── metadata/
├── reports/
└── artifacts/
```

FTP provides transport, not trust.

## 4. Cross-Zone Telemetry Boundary

### Production → External Relay

Known capability:

- Production has a relay path through the public microservice gateway/domain `api-dev.com`.

Target design:

- Production Controller pushes sanitized deployment/release status events outbound through HTTPS.
- The external Control Plane/Event Receiver consumes those events.
- The channel is telemetry/event oriented, not a general remote-command path into Production.

Required verification:

- DNS resolution from Production.
- NAT path.
- Reverse proxy/gateway hops.
- TLS termination location.
- Authentication mechanism.
- Request body limits.
- Timeout/retry behavior.
- Final receiver location.

## 5. Target Management Components

### `devops-control-01`

Zone:

- Engineering / Management.

Responsibilities:

- Operations Portal.
- Release lifecycle metadata.
- Event Store.
- Tool Gateway.
- Audit.

### `gitlab-runner-release-01`

Zone:

- Engineering.

Responsibilities:

- Build.
- Test.
- Config validation.
- Release notes.
- Package.
- Sign.
- FTP publish.

Must not:

- SSH/RDP directly into Production for deployment.

### `prod-automation-01`

Zone:

- Production.

Responsibilities:

- Release intake and quarantine.
- Signature/checksum/manifest validation.
- Local approval.
- Deployment execution.
- Health checks.
- Rollback.
- Local audit/state.
- Outbound sanitized events.

### `ai-agent-01`

Zone:

- Engineering / Management.

Phase 1 responsibilities:

- Read-only investigation and planning through the Tool Gateway.

Must not:

- Have direct Production network access.
- Hold direct Production credentials.
- Execute arbitrary shell or SQL.

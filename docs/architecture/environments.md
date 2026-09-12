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

Verified internal service path:

- Internal DNS resolves `api-dev.wepod.ir` to `10.20.19.49`.
- A Production-zone Linux host at `10.20.19.81` reaches `10.20.19.49` directly on its connected interface.
- HTTPS on `10.20.19.49:443` is reachable from that Linux host.
- HTTP response identifies Microsoft IIS 10.0.
- A request to `/` returns HTTP 404, which confirms connectivity through DNS, routing, TCP, TLS and HTTP to the internal endpoint even though the root route is not defined.

External traffic path and internal traffic path are therefore not identical. The external path may traverse CDN before reaching the gateway, while internal Production-zone traffic uses split/internal DNS and reaches `10.20.19.49` directly.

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

Transport topology is not a single FTP server. The current flow is:

```text
Engineering / Non-Production
        │
        ▼
Non-Production FTP landing
        │
        │ asynchronous transfer job
        │ observed delay: at least ~1–2 minutes
        ▼
Production FTP landing
        │
        ▼
Production zone
```

Verified/observed behavior:

- The Non-Production and Production FTP endpoints appear similar from the user perspective but are distinct endpoints/servers.
- Upload happens first to the Non-Production FTP side.
- A separate transfer job copies files toward the Production FTP side.
- The transfer is not instantaneous.
- Any uploaded file type may be propagated by the transfer job.
- Files can become visible on the Production side before their full size has arrived; observed file size can grow over time until transfer completes.
- Rename is available on the Non-Production FTP side.
- Active vs Passive FTP mode is still unknown and is not currently architecture-critical.

Design consequence:

- File existence on the Production landing area MUST NOT be treated as release readiness.
- The Production Controller must tolerate partially copied files and must validate completion independently before importing a release.

Target design:

- GitLab CI creates a signed Release Bundle.
- FTP remains transport only.
- Production Controller treats all inbound files as untrusted/incomplete until readiness conditions pass.
- Recommended readiness contract uses a release marker with expected filename, size and SHA-256, plus file-stability checks and cryptographic verification before state becomes `READY`.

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

FTP provides transport, not trust and not completion semantics.

## 4. Cross-Zone Telemetry Boundary

### Production → Internal Gateway / External Control Plane Path

Verified internal capability:

- Production internal DNS resolves `api-dev.wepod.ir` to `10.20.19.49`.
- Production-zone Linux connectivity to `10.20.19.49:443` is working.
- HTTPS negotiation succeeds and the endpoint responds through Microsoft IIS 10.0.
- This confirms a viable Production-side HTTPS path to the internal gateway endpoint.

Known external-facing architecture:

```text
External client
   ↓
CDN
   ↓
api-dev
   ↓
Gateway
   ↓
Production host/service
```

Internal Production traffic uses a different path due to split/internal DNS:

```text
Production host
   ↓
Internal DNS
   ↓
api-dev.wepod.ir = 10.20.19.49
   ↓
IIS / Gateway
   ↓
Production service path
```

Target telemetry design:

- Production Controller pushes sanitized deployment/release status events through a narrowly defined HTTPS route.
- The channel is telemetry/event oriented, not a general remote-command path into Production.
- No `/deploy`, `/restart`, `/execute`, arbitrary shell or arbitrary SQL endpoint should be exposed through this path.

Still to verify before Architecture Freeze:

- Exact external-to-internal reverse-proxy hop sequence after CDN.
- Whether the future Event Receiver is hosted behind the existing gateway or on a separate backend/route.
- Authentication mechanism for Production-originated events.
- Request body limits.
- Timeout/retry behavior.
- Any firewall/ACL changes required for `prod-automation-01`.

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
- FTP publish to the Non-Production landing endpoint.

Must not:

- SSH/RDP directly into Production for deployment.

### `prod-automation-01`

Zone:

- Production.

Responsibilities:

- Release intake and quarantine.
- Partial-transfer tolerance and readiness validation.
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

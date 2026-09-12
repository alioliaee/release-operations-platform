# System Inventory Baseline

This document records logical roles only. Do not store passwords, tokens, private keys, connection strings, or other secrets here.

## Connected / Engineering Zone

### Developer Workstation

Responsibilities:

- Source-code development.
- Direct access to GitLab, Jira, Jenkins, FTP, and the Internet.
- Administrative preparation of release tooling.

Production access:

- No direct Production access.
- Operational access occurs through VDI and approved Production-side paths.

### GitLab

Responsibilities:

- Source control.
- Merge requests and tags.
- Target CI/CD engine for build, test, validation, packaging, signing, and FTP publishing.

### Jenkins

Responsibilities today:

- Current CI/CD and release orchestration.
- Build/package/config/report/publish activities.

Target state:

- Deprecate only after GitLab CI produces equivalent trusted outputs for at least two real releases.

### Jira

Responsibilities:

- Organizational issue/work tracking.
- Release context for future Control Plane and Agent read-only tooling.

### FTP

Direction:

- Engineering → Production.

Capabilities:

- Upload-only from the Engineering perspective.

Target use:

- Artifact transport only.
- It is not a trust mechanism and must not authorize deployment by itself.

## Production / Isolated Zone

### VDI Access Boundary

Purpose:

- Human entry point into the isolated operational environment.

### Beta Linux Host

Known access:

- SSH is available from the approved Production-side management context.

Target role:

- Beta deployment and validation target.

### Microservice Gateway / Windows Host

Known access:

- Remote Desktop is available from the approved VDI path.

Responsibilities:

- Hosts or fronts the microservice gateway and related operational services.

### Oracle Database

Purpose:

- Operational database service.

Target automation stance:

- Read/health/schema-version checks first.
- No arbitrary SQL capability for AI tooling.

### Redis

Purpose:

- Operational cache/data service.

Target automation stance:

- Diagnostics and health only unless a separately approved use case exists.

### RabbitMQ

Purpose:

- Operational messaging service.

Target automation stance:

- Read/diagnostic access first.

### Elastic

Purpose:

- Operational logging and diagnostics.

Target automation stance:

- Read-only deployment diagnostics and summarized telemetry.

### Future Production Automation Host

Proposed logical name:

- `prod-automation-01`

Target responsibilities:

- Release intake.
- Quarantine and validation.
- Local approval workflow.
- Deployment execution.
- Health checks.
- Rollback.
- Local audit/state.
- Sanitized outbound deployment events.

## Cross-Zone Channels

### Artifact Channel

Direction:

- Engineering → Production.

Transport:

- Existing one-way FTP.

Target payload:

- Signed release bundle with manifest, deployment plan, checksums, signature, reports, and application artifacts.

### Telemetry Channel

Direction:

- Production → outside/Engineering.

Transport:

- HTTPS through the existing public microservice relay/gateway path.

Known endpoint context:

- `api-dev.com`.

Target payload:

- Sanitized release/deployment lifecycle events only.

Status:

- `VERIFY`: exact DNS, NAT, reverse-proxy, authentication, routing, and destination flow must be confirmed before implementation.

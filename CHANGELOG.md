# Project Change Log

## 2026-09-16 — Configuration Change Control

### Added

- Promoted the legacy ServiceStore configuration editor capability into `components/configuration_management/` as a UI-independent platform component.
- Added release-correlated `ConfigurationChangeRequest` and `ConfigurationChangeService` orchestration.
- Added actor identity, approval metadata, change/correlation IDs, reason, environment and platform context.
- Added `preview_change()` so operators/workflows receive canonical `before_hash`, `after_hash` and redacted field-level diff before applying.
- Protected-environment writes now require an expected baseline hash from preview and reject stale baselines.
- Protected-environment approvals are bound to the exact reviewed desired-config hash to prevent approval reuse against a different payload.
- Added append-only audit event types: `VALIDATED`, `APPLIED`, `FAILED`, `REJECTED` and `NO_CHANGE`.
- Added sensitive-value redaction for common password/token/API-key/connection-string/private-key paths.
- Added `SQLiteAuditSink` behind the `AuditSink` abstraction as an initial durable adapter.
- Added architecture documentation under `docs/architecture/configuration-change-control.md`.
- Expanded automated configuration-management coverage to 18 passing unit tests locally before repository update.

### Default Policy

- All configuration writes require a `release_id`.
- `prod` and `production` are protected environments by default.
- Protected environments require approval and reject requester self-approval.
- Protected environments require a preview baseline hash and an approval-bound desired configuration hash.
- Policy remains configurable so final Security/Ops rules can be applied without rewriting the domain orchestration.

### Remaining Integration

- Expose preview/apply through the Operations Portal/API.
- Derive actor identity from authenticated platform identity rather than caller input.
- Issue approvals server-side from the reviewed preview, including future internal-messenger approval integration.
- Replace/wrap SQLite with the shared Control Plane Event Store when persistence technology is finalized.
- Finalize four-eyes and emergency/out-of-release configuration-change policy.

## 2026-09-12 — Day 1 Baseline

### Added

- Initialized the `release-operations-platform` private GitHub repository as the canonical project workspace.
- Added the Architecture Decision Record template under `docs/adr/ADR-000-template.md`.
- Added the current tool inventory covering the Deployment Agent, configuration merge/quality-gate tooling, release-note generation, Jenkins, FTP, GitLab, Jira and the Production relay path.
- Added the logical system and environment inventory for Engineering and isolated Production zones.
- Documented the initial trust boundaries:
  - Engineering → Production artifact path through one-way FTP.
  - Production → outside telemetry path through the existing HTTPS relay.
- Added the target component baseline for:
  - Operations Control Plane.
  - GitLab Release Runner.
  - Production Controller / Deployment Executor.
  - Event Receiver.
  - AI Agent Runtime.
- Verified the Jenkins migration inventory against the current unified Jenkins pipeline supplied on 2026-09-12.
- Classified Jenkins responsibilities into `MIGRATE`, `MIGRATE + REFACTOR`, `REDESIGN`, and `REMOVE FROM CI`.

### Verified Jenkins Findings

- The current pipeline stages are:
  1. `Initialize & Versioning`
  2. `Build & Test`
  3. `Release Notes & Jira`
  4. `Configuration Merge & Quality Gate`
  5. `Configuration Review Approval`
  6. `Packaging & Verification`
  7. `Publish to FTP`
  8. `Deploy with Agent`
- Versioning rules, FileVersion verification and release metadata are currently embedded in Jenkins logic.
- Jira integration includes both read/report behavior and a write side effect that creates Jira versions.
- Configuration merge/quality-gate behavior is substantial enough to become a first-class platform capability.
- Packaging already verifies the primary assembly FileVersion, root `version.json`, ZIP existence/size and SHA-256.
- Direct Deployment Agent invocation is synchronous and uses TOTP authentication; target architecture moves deployment execution out of CI.

### Architecture Direction Confirmed

- Jenkins is a migration source, not the target control plane.
- GitLab CI will own build, test, release preparation, validation, packaging, signing and FTP publication.
- Production deployment execution will move to the Production Controller / Deployment Executor.
- AI Agent Phase 1 remains outside Production and read-only through typed tools.
- FTP remains transport only and must not be treated as a trust mechanism.
- Production execution remains locally human-gated in Phase 1.

### Day 1 Task Status

- `ROP-001` — Canonical project repository/structure: **Complete**.
- `ROP-002` — ADR template and project change log: **Complete**.
- `ROP-003` — Current tool inventory: **Complete baseline**.
- `ROP-004` — Environments and logical hosts inventory: **Complete baseline**.
- `ROP-005` — Jenkins stages and migration classification: **Complete for the supplied unified pipeline**.

### Next Verification Work

- Verify the exact Production → public relay DNS/NAT/reverse-proxy path.
- Verify FTP transfer/completion behavior so partial uploads cannot be consumed as releases.
- Define service-account scopes and network ACL requirements.
- Identify any Jenkins jobs outside the supplied unified pipeline that remain in scope.

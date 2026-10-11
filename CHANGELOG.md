# Project Change Log

## 2026-10-11 — Configuration Check Redesign

### Fixed

- Secrets no longer reach configuration reports at any depth: nested keys, passwords inside connection strings and credentials in URLs are hidden; environment-only keys show key names only.
- A `null` value in the new build filled by the environment is a normal update (`VALUE_SET`) instead of a FATAL type change; an environment `null` is a REVIEW (`VALUE_CLEARED`).
- The merge now applies exactly what the report says (type-aware comparison instead of trimmed text); StartupJobs names are matched the same way in analysis and merge.

### Added

- `merge-json.py --gate`: one call that matches environment files by relative path, merges, compares findings with the last approved build (only new findings need a decision), lists final-configuration changes since that build, applies `config-rules.json` rule files and writes one Config-Review report.
- Optional `CONFIG_REVIEW_SECRET_KEY` so a changed secret is shown as changed without revealing it.
- `tools/config-merge/config-rules.example.json` and `tools/jenkins/Jenkinsfile` (reference copy of the pipeline using the gate and the Deployment Agent v2 release flow).
- `tests/config_merge/` regression tests, run by the Operations Portal workflow.

### Changed

- An environment file matching several build files by name, or two environment files targeting one build file, now blocks the build instead of merging into all matches.

## 2026-09-16 — Git-backed Configuration Portal Workflow

### Changed

- Replaced the primary manual upload/merge Config UX with two explicit workflows: read-only Release Config Review and Git-backed Change Configuration.
- Release Config Review now compares release/build output against `xbank.cicd` environment configuration and renders only structural differences and file-level findings.
- Change Configuration now reads the current `xbank.cicd` file, previews a structural diff, binds the proposal to the observed branch/file baseline, and can create a GitLab branch + commit + Merge Request.
- The Portal never auto-merges the MR and does not treat a merged MR as proof that Production was updated.
- Added CSRF protection to state-changing configuration forms.
- Added GitLab MR status synchronization into Portal history so merged-by / merged-at evidence can be surfaced when API access is configured.
- Added `CONFIG_CHANGE` as the planned out-of-release configuration change reference; emergency changes remain a distinct path.
- Added ADR-007 documenting the Git-backed configuration review/change decision.

### Tests

- Added regression coverage for read-only release review, config change preview, GitLab branch/commit/MR creation, and the new Portal routes.

## 2026-09-16 — Transitional Release Tool Import

### Added

- Imported the current configuration merge / SAFE-REVIEW-FATAL quality-gate engine to `tools/config-merge/merge-json.py` without changing its compatibility behavior.
- Imported the current Git/Jira HTML release-notes generator to `tools/release-notes/generate-release-notes.py` as the platform migration baseline.
- Added `tools/README.md` and per-tool usage/transition notes so both utilities remain usable outside Jenkins during migration.
- Updated the tool inventory and root component list with the canonical platform-repository locations.

### Transition direction

- Active compatibility tools live under `tools/`, not `tools/legacy/`.
- Jenkins may continue executing its existing `xbank.cicd` copies during the overlap, but behavior changes must not drift silently from the platform-repository baselines.
- The future Operations Portal must call reusable backend capabilities rather than duplicate merge or release-note rules in UI code.

## 2026-09-16 — Jira Operation Mining & Typed Operations Baseline

### Added

- Added aggregate Jira operation mining for 877 issues covering 2025-03-26 through 2026-09-16; the raw Jira export is intentionally not committed.
- Added the Operations Capability Map using `Catalog -> Workflow -> Controlled Execution`.
- Added the shared typed operation domain model: request, immutable plan/hash, approval, provider execution, verification and evidence.
- Added ADR-006 accepting a typed Operation Control Plane rather than separate tool islands or a generic shell/SQL executor.
- Added the capability backlog for ReleaseOps, Jira intake, ConfigOps integration, AccessOps, AssetOps, DataOps, IntegrationOps, MessagingOps, ObservabilityOps, JobOps and OAuth/SecretOps.
- Kept Deployment Agent durable execution as the ReleaseOps provider rather than duplicating deployment logic in the Control Plane.
- Reused the existing ConfigOps four-eyes / Release-or-Emergency workflow as implemented capability rather than adding duplicate backlog work.
- Preserved existing Messenger ROP-120..124 work; no duplicate Messenger epic was created.

### Documentation consistency

- Clarified that Internal Messenger/WSS remains read-only in Phase 1 under ADR-005.
- ConfigOps state-changing approval/apply is exposed through authenticated Control Plane/Portal boundaries in Phase 1.
- A future state-changing Messenger approval transport still requires the separate ADR/security review already mandated by ADR-005.

## 2026-09-16 — Configuration Approval Workflow & Policy Finalization

### Accepted Policy

- Production configuration changes require strict four-eyes approval: requester and approver must be two different human identities.
- Service identities cannot replace either human in the Production approval pair.
- Configuration changes may occur without a release when they carry an auditable `emergency_change_id`.
- Emergency Production changes do not bypass approval, preview, hash-integrity, or audit controls.

### Added

- Added `IdentityKind` to distinguish human and service identities.
- Replaced release-only correlation with a change-reference model supporting `release_id` and/or `emergency_change_id`.
- Added `ConfigurationApprovalWorkflow` implementing Preview -> Request -> Approve -> Apply.
- Added workflow states `READY`, `PENDING_APPROVAL`, `APPROVED`, and `COMPLETED`.
- Added `InMemoryConfigurationChangeStore` and durable `SQLiteConfigurationChangeStore`.
- Workflow persistence stores only metadata, hashes and redacted diff; raw desired configuration and ServiceStore credentials are not persisted.
- Apply requires the desired configuration to be resubmitted and verifies it against the reviewed/approved `after_hash`.
- Added framework-neutral API contract under `docs/architecture/configuration-management-api-v1.md`.
- Expanded local automated coverage to 32 passing configuration-management tests before repository update.

## 2026-09-16 — Configuration Change Control

### Added

- Promoted the legacy ServiceStore configuration editor capability into `components/configuration_management/` as a UI-independent platform component.
- Added `ConfigurationChangeRequest` and `ConfigurationChangeService` orchestration.
- Added actor identity, approval metadata, change/correlation IDs, reason, environment and platform context.
- Added `preview_change()` so operators/workflows receive canonical `before_hash`, `after_hash` and redacted field-level diff before applying.
- Protected-environment writes require an expected baseline hash from preview and reject stale baselines.
- Protected-environment approvals are bound to the exact reviewed desired-config hash to prevent approval reuse against a different payload.
- Added append-only audit event types: `VALIDATED`, `APPLIED`, `FAILED`, `REJECTED` and `NO_CHANGE`.
- Added sensitive-value redaction for common password/token/API-key/connection-string/private-key paths.
- Added `SQLiteAuditSink` behind the `AuditSink` abstraction as an initial durable adapter.
- Added architecture documentation under `docs/architecture/configuration-change-control.md`.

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

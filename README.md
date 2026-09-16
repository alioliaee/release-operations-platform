# Release & Operations Platform

Internal platform for release management, configuration validation,
deployment orchestration, production telemetry, and bounded AI-assisted operations.

## Product Model

The platform is evolving around:

`Catalog -> Workflow -> Controlled Execution`

Repeated operational work is represented as typed operations with common policy,
approval, execution, verification, evidence and audit behavior. Domain systems remain
authoritative through narrow providers; the Control Plane does not become a generic
shell/SQL executor.

## Current Goals

- Migrate release pipeline from Jenkins to GitLab CI
- Standardize signed release bundles
- Build Production Release Controller
- Implement deployment progress, timeout and rollback
- Implement Production-to-Control-Plane telemetry
- Build Operations Portal
- Introduce a read-only bounded AI Operations Agent
- Establish the typed Operation Catalog / lifecycle
- Add Jira operations intake without making Jira an execution authority
- Integrate the existing ConfigOps workflow and add AccessOps using the shared policy/approval/audit core

## Current Components

- `apps/operations_portal/` — operator-facing Portal with Git-backed Release Config Review, controlled `xbank.cicd` change proposals/MR creation, release intelligence and operation history.
- `components/configuration_management/` — UI-independent ServiceStore client, structural JSON diff, Release/Emergency Change correlation, strict Production four-eyes approval, preview/baseline protection, approval binding, durable workflow metadata and append-only audit support.
- `tools/config-merge/` — active transitional release-time Base/Override merge and SAFE/REVIEW/FATAL quality-gate capability imported from the current Jenkins flow.
- `tools/release-notes/` — active transitional Git/Jira release-notes generator imported from the current Jenkins flow.
- `tools/legacy/servicestore-editor/` — migration notes for the reviewed Tkinter ServiceStore editor.
- `docs/architecture/configuration-change-control.md` — configuration review/approval/apply integrity and audit contract.
- `docs/architecture/configuration-management-api-v1.md` — framework-neutral ConfigOps HTTP contract.
- `docs/architecture/operations-capability-map.md` — product capability map and existing-tool disposition.
- `docs/architecture/operation-domain-model.md` — shared typed operation lifecycle/domain model.
- `docs/adr/ADR-007-git-backed-configuration-workflow.md` — accepted split between read-only release review and Git-backed configuration change/MR workflow.
- `docs/research/jira-operation-mining-2025-03-26-to-2026-09-16.md` — aggregate Jira workload evidence for capability prioritization.
- `docs/planning/operations-capability-backlog.md` — epic/story backlog derived from the operation mining.
- `docs/adr/ADR-006-typed-operation-control-plane.md` — decision record for the common operation control plane.
- `docs/architecture/` — accepted target architecture and supporting architecture records.

## Phase 1 Safety Boundaries

- Production state-changing operations use a strict four-eyes rule: requester and approver are two different humans.
- AI has no direct Production route or credentials.
- Internal Messenger/WSS is read-only in Phase 1; state-changing chat approval requires a separate ADR/security review.
- No arbitrary shell, PowerShell or SQL execution capability is exposed as an operation.
- A merged configuration MR changes Git-backed source of truth; Production apply remains a separate controlled operation.

## Security

Do not commit:

- passwords
- API tokens
- private keys
- PFX files
- production secrets
- database connection strings
- sensitive production topology details
- raw Jira exports containing unnecessary user/operational metadata

# Current Tool Inventory

Status: Baseline inventory. Items marked `VERIFY` must be confirmed against the live environment before they are treated as architecture facts.

| Tool / Capability | Current Purpose | Technology | Input | Output | Current Pain Points | Target Role | Status |
|---|---|---|---|---|---|---|---|
| Deployment Agent | Deploy packaged microservices | Python / FastAPI | Release ZIP / deployment request | Deployed version / execution result | Request is effectively single-stage; long uploads/deployments have weak progress and timeout visibility | Production Deployment Executor | Keep + Refactor |
| Configuration Merge | Merge and validate environment configuration. Imported baseline now lives at `tools/config-merge/merge-json.py`. | Python | Base config + override/environment config | Merged config + findings/report | Policy knowledge is embedded in the compatibility engine and part of orchestration still lives in Jenkins | Release-time Configuration Validation / CI Quality Gate / Portal capability | Keep + Refactor |
| Configuration Quality Gate | Detect configuration mismatches and review findings through the imported `tools/config-merge/` compatibility capability | Python + HTML report | Merge results | Pass/fail + review findings | Needs stable policy/version metadata, deterministic path resolution and regression coverage before refactor | Release Validation | Keep + Refactor |
| Release Notes Generator | Produce Jira-aware HTML release notes. Imported baseline now lives at `tools/release-notes/generate-release-notes.py`. | Python / HTML | Version tags, Git history and Jira metadata | HTML release notes | Standalone compatibility implementation; security/error semantics and machine-readable output need hardening | Release Intelligence / release metadata capability | Keep + Integrate |
| Jenkins Pipeline | Current build/package/release orchestration | Jenkins / Groovy | Git source + configuration + credentials | Build artifacts, reports, FTP publish, deploy trigger | Pipeline has accumulated multiple responsibilities and is a migration target | Replaced by GitLab CI | Migrate |
| FTP Transfer | Move release artifacts into isolated Production | FTP | Release package | File in Production landing area | One-way transfer; no trustworthy status return channel by itself | Artifact Channel only | Keep |
| GitLab | Source control and future CI/CD | GitLab | Source / tags / MRs | Source history, pipeline metadata, artifacts | CI migration not complete | SCM + CI/CD + release metadata | Expand |
| Jira | Organizational work tracking | Jira | Issues / release context | Work-item metadata | Must not become a hard runtime dependency for Production | Read-only release context for Control Plane / Agent | Keep |
| Production HTTPS Relay | Existing Production-to-outside path through public microservice gateway | HTTPS | Production-originated request | Public relay request | Exact DNS/NAT/reverse-proxy path must be verified | Sanitized deployment telemetry channel | VERIFY |

## Configuration policies already known

The current configuration tooling contains important policies that must survive migration:

- `Kestrel` configuration is preserved from the override/environment side where required.
- `StartupJobs` requires special handling and should keep the intended code/base source-of-truth behavior.
- URL configuration has special handling and should not be modified blindly by generic merge logic.
- Fatal mismatches must stop a release; review-only findings must remain visible without being silently ignored.

These rules must be covered by regression tests before the Jenkins path is retired.

## Transitional source-of-truth note

The copies under `tools/config-merge/` and `tools/release-notes/` are now the platform repository baseline for future refactor and Portal integration. The current Jenkins job may continue to execute compatibility copies from the existing `xbank.cicd` repository until the CI migration changes its runtime source. During this overlap, behavior changes must be synchronized deliberately and verified by regression tests; the two copies must not drift silently.

## Inventory questions to complete

For each tool, confirm:

1. Repository or filesystem location.
2. Runtime and version.
3. Exact invocation command or service entrypoint.
4. Inputs and outputs.
5. Required identity/credential class (do not store credential values here).
6. Failure behavior.
7. Current consumers.
8. Target disposition: keep, refactor, migrate, redesign, or remove.

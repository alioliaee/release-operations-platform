# Current Tool Inventory

Status: Baseline inventory. Items marked `VERIFY` must be confirmed against the live environment before they are treated as architecture facts.

| Tool / Capability | Current Purpose | Technology | Input | Output | Current Pain Points | Target Role | Status |
|---|---|---|---|---|---|---|---|
| Deployment Agent | Deploy packaged microservices | Python / FastAPI | Release ZIP / deployment request | Deployed version / execution result | Request is effectively single-stage; long uploads/deployments have weak progress and timeout visibility | Production Deployment Executor | Keep + Refactor |
| Configuration Merge | Merge and validate environment configuration | Python | Base config + override/environment config | Merged config + findings/report | Exists as a separate utility; policy knowledge is embedded in scripts | Configuration Service / CI Quality Gate | Keep + Refactor |
| Configuration Quality Gate | Detect configuration mismatches and review findings | Python + HTML report | Merge results | Pass/fail + review findings | Needs clear fatal vs review rules and standardized machine-readable output | Release Validation | Keep + Refactor |
| Release Notes Generator | Produce HTML release notes | Script / HTML | Version, source history and work-item metadata | HTML release notes | Standalone capability; not yet part of a standard release object | Release Intelligence Service | Keep + Integrate |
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

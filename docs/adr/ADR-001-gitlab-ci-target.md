# ADR-001: GitLab CI Is the Target Release Pipeline

## Status

Accepted for Phase 1 project design. Organizational implementation approvals remain required where applicable.

## Date

2026-09-12

## Context

The current Jenkins pipeline performs source checkout, versioning, build/test, configuration merge and quality gate, release-note generation, Jira mutation, packaging/integrity verification, FTP publication, and optional synchronous Deployment Agent execution.

This has made Jenkins both a CI engine and an orchestration/control surface. The project needs a cleaner separation between build/release creation and Production deployment execution.

GitLab already hosts the application source and is the intended long-term CI/CD platform.

## Decision

GitLab CI becomes the target system for release creation responsibilities:

- source checkout and tag/version validation;
- build and test;
- configuration merge/quality gate;
- release-note generation;
- release bundle construction;
- checksums and signing;
- publication to the Non-Production FTP landing endpoint.

Jenkins remains transitional only during migration and equivalence testing.

Production deployment execution is explicitly not moved into GitLab CI. It moves to the Production Controller inside the Production zone.

## Alternatives Considered

### Keep Jenkins as the long-term release orchestrator

Rejected because it preserves the current coupling and duplicate platform responsibilities.

### Rebuild the current Jenkins pipeline one-for-one in GitLab CI

Rejected because it would migrate the existing architecture problem rather than solve it.

## Consequences

### Positive

- Source and CI lifecycle converge in GitLab.
- Jenkins-specific Groovy logic can be extracted into versioned scripts/services.
- Production execution is isolated from CI.
- Release bundles become the stable contract between Engineering and Production.

### Negative / Trade-offs

- Migration requires temporary parallel operation.
- Current Jenkins behavior must be regression-tested before retirement.
- Personal PAT/Jira credentials currently used by Jenkins must be replaced by non-personal identities.

## Security Impact

GitLab release jobs must use least-privilege non-personal identities. The release runner must not receive SSH/RDP access to Production.

## Operational Impact

Jenkins must remain available until at least two real releases have been compared successfully and rollback/fallback criteria are documented.

## Validation / Exit Criteria

- [ ] Versioning behavior is reproduced or intentionally changed via separate ADR.
- [ ] Build/test outputs are accepted as equivalent.
- [ ] Configuration quality gate is regression-tested.
- [ ] Release notes and required Jira workflow are preserved.
- [ ] Signed release bundle is produced and published through FTP.
- [ ] Production deployment no longer depends on Jenkins.
- [ ] At least two real releases are compared before Jenkins retirement.

## Related Components

- `gitlab-runner-release-01`
- Configuration Service
- Release Note Service
- Production Controller

## Related ADRs

- ADR-002
- ADR-003

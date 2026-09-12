# Jenkins → GitLab CI Migration Inventory

Status: Initial baseline derived from the current release workflow. Exact stage names and ordering must be verified against the live Jenkins pipeline before migration work starts.

## Classification

Use only these dispositions:

- `MIGRATE` — same responsibility moves to GitLab CI.
- `MIGRATE + REFACTOR` — responsibility remains but implementation/interface must improve.
- `REDESIGN` — outcome remains useful but current shape should not be copied.
- `REMOVE` — responsibility must leave the CI pipeline entirely.

## Initial stage map

| Order | Current Capability / Stage | Current Purpose | Target Disposition | Target Location | Notes |
|---:|---|---|---|---|---|
| 1 | Source checkout | Clone source from GitLab | MIGRATE | GitLab CI | Native CI responsibility. |
| 2 | Version/tag validation | Validate build/release version | MIGRATE | GitLab CI | Fail early before expensive build work. |
| 3 | Build | Build target microservices | MIGRATE | GitLab CI | Outputs must be compared with Jenkins during transition. |
| 4 | Tests | Execute available automated tests | MIGRATE | GitLab CI | Test failure blocks packaging. |
| 5 | Configuration merge | Merge code/base/environment configuration | MIGRATE + REFACTOR | GitLab CI / Configuration Service | Preserve known Kestrel, StartupJobs and URL policies. |
| 6 | Configuration Quality Gate | Detect fatal mismatches/review findings | MIGRATE + REFACTOR | GitLab CI | Must produce machine-readable result plus HTML report. |
| 7 | Configuration review approval | Human review of configuration findings | REDESIGN | Control Plane / GitLab approval boundary | Do not blindly reproduce Jenkins UI behavior. |
| 8 | Release notes | Generate human-readable release notes | MIGRATE + REFACTOR | GitLab CI / Release Note Service | Produce both HTML and JSON/structured metadata. |
| 9 | Packaging | Produce per-service release ZIP/artifact | MIGRATE | GitLab CI | Package structure must become standardized. |
| 10 | Artifact/version verification | Verify expected version inside package | MIGRATE + REFACTOR | GitLab CI | Later complemented by checksums/signature. |
| 11 | Release manifest/checksums/signature | Not fully standardized today | REDESIGN | GitLab CI Release Bundle stage | New trust boundary requirement. |
| 12 | FTP publish | Push release artifact toward Production | MIGRATE | GitLab CI release runner | FTP remains transport only. |
| 13 | Deployment trigger/orchestration | Start deployment from CI pipeline | REMOVE | Production Controller | CI must not become the Production execution engine. |
| 14 | Deployment status/progress | Current execution feedback | REDESIGN | Production Controller + Event Receiver | Job-based states, progress, timeout and telemetry. |
| 15 | Rollback | Restore previous version after failure | REDESIGN | Production Controller | Must be deterministic and tied to known-good release state. |

## Known Jenkins workflow details to verify

The current pipeline has previously included or evolved around stages such as:

- Configuration Merge & Quality Gate.
- Configuration Review Approval.
- Packaging & Verification.
- Publish to FTP.
- Deploy with Agent.
- HTML configuration review/report output.

Before Week 2 implementation, export the current Jenkinsfile/Groovy pipeline and complete the table with:

- exact stage name;
- actual order;
- scripts/commands called;
- input and output paths;
- credentials by logical identity only;
- artifacts retained;
- manual approvals;
- failure/timeout behavior.

## Jenkins deprecation rule

Jenkins must not be removed when the GitLab pipeline merely "works once".

Minimum retirement criteria:

1. GitLab produces the expected application artifacts.
2. Configuration results are equivalent or intentionally improved.
3. Version metadata is correct.
4. Signed release bundles transfer successfully through FTP.
5. At least two real releases have been compared between Jenkins and GitLab paths.
6. Production rollback does not depend on Jenkins.
7. A documented fallback window exists before final shutdown.

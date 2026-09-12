# Jenkins → GitLab CI Migration Inventory

Status: **Verified against the current Jenkins pipeline supplied on 2026-09-12.**

This document records what the current pipeline actually does, then classifies each responsibility for the target Release & Operations Platform.

## Classification

- `MIGRATE` — move the same responsibility to GitLab CI.
- `MIGRATE + REFACTOR` — preserve the responsibility but improve implementation/interface.
- `REDESIGN` — preserve the outcome, but do not copy the current Jenkins behavior.
- `REMOVE FROM CI` — responsibility must leave CI and move to another component.

## Current pipeline parameters

The current pipeline exposes these operator-controlled parameters:

| Parameter | Purpose | Target note |
|---|---|---|
| `USER_CHOICE` | Select application/project | Keep as release/project input, but source from GitLab project context where possible. |
| `ENV_CHOICE` | `production`, `beta`, `sandbox` | Keep, but separate release creation from Production execution. |
| `CUSTOM_BRANCH` | Override environment-derived branch | REDESIGN; arbitrary branch + Production semantics should be tightly controlled. |
| `RUNTIME_CHOICE` | `windows`, `linux`, `none` | Keep as build parameter where required. |
| `BUILD_INTERNAL_APP` | Include XBank InternalApp | Keep if still operationally required. |
| `MERGE_CONFIGS` | Enable JSON configuration merge | Keep temporarily; target Production releases should not bypass required config validation. |
| `RUN_TESTS` | Enable tests | REDESIGN; protected release pipelines should not allow required tests to be casually disabled. |
| `BUILD_DISASTER_RELEASE` | Build Disaster release | Keep but model as explicit release type/profile. |
| `DEPLOY_WITH_AGENT` | Deploy verified ZIP through Deployment Agent | REMOVE FROM CI for target architecture. |

## Exact current stage map

| Order | Jenkins stage | What it currently does | Important inputs / dependencies | Current outputs / side effects | Target disposition | Target location |
|---:|---|---|---|---|---|---|
| 1 | `Initialize & Versioning` | Resolves branch/environment, checks source repo, cleans generated workspace, clones source and CI/CD repo, calculates FileVersion/InformationalVersion/tag/commit metadata, validates Agent mapping | GitLab source repositories, `xbank.cicd`, `Jenkins_PAT`, PowerShell | Workspace source; version metadata in environment variables; CI/CD scripts checked out | MIGRATE + REFACTOR | GitLab CI `prepare` / `version` jobs |
| 2 | `Build & Test` | Runs `dotnet publish`, optional InternalApp build, optional Disaster build, optional unit tests | NuGet managed config, .NET SDK, runtime selection | `Deployment/publish`, optional `publish-InternalApp`, optional `Deployment-Disaster/publish`; test result via exit status | MIGRATE + REFACTOR | GitLab CI build/test jobs |
| 3 | `Release Notes & Jira` | Generates `ReleaseNotes.html` from tags/Jira, then creates/ensures Jira Fix Version | `jira-basic-auth`, Python release-note script, Git tags | HTML release notes; **write side effect in Jira** | SPLIT: MIGRATE + REDESIGN | Release Note Service / GitLab CI; Jira mutation behind explicit release workflow/tool |
| 4 | `Configuration Merge & Quality Gate` | Runs batched JSON merges, detects SAFE/REVIEW/FATAL states, creates JSON/text/HTML reports, archives/publishes report, blocks on FATAL | `merge-json.py`, environment config repo, built publish tree | Mutated publish configs; JSON reports; HTML visual diff; summary/review files; pass/fail gate | MIGRATE + REFACTOR | Configuration Service + GitLab CI gate |
| 5 | `Configuration Review Approval` | Pauses up to 45 minutes for human approval when REVIEW findings exist; optionally restricts approvers | Jenkins permissions / optional approver list | `config-merge-approval.txt`, audit-like approval record | REDESIGN | GitLab approval / Control Plane release approval |
| 6 | `Packaging & Verification` | Builds final ZIP, injects version metadata and release notes, checks primary assembly FileVersion, checks root `version.json`, calculates SHA256, archives ZIP and produces HTML download report | Built deployment directory, PowerShell, FileVersion metadata | ZIP artifact(s), SHA256 shown in report, Jenkins artifact archive, release artifact HTML | MIGRATE + REFACTOR | GitLab CI Release Bundle stage |
| 7 | `🚀 Publish to FTP` | Uploads `*.zip` to configured FTP `/deploy` | Jenkins FTP publisher config `Fanapsoft` | Files transferred across current one-way artifact path | MIGRATE | Dedicated GitLab release runner |
| 8 | `🚀 Deploy with Agent` | If enabled, generates TOTP and POSTs verified ZIP directly to Deployment Agent; checks returned status/version | `deploy-agent-totp-secret`, Python, Deployment Agent HTTPS endpoint | **Remote deployment side effect** | REMOVE FROM CI | Production Controller / Deployment Executor |

## Stage details and migration decisions

### 1. Initialize & Versioning

Current behavior worth preserving:

- Environment maps to source branch:
  - `production` → `Bank` / `Production`
  - `beta` → `BankBeta` / `Staging`
  - `sandbox` → `Sandbox` / `Staging`
- A custom branch forces `ENVIRONMENT_NAME=Production` in the current pipeline. This must be reviewed because branch choice and deployment environment are currently coupled.
- Repository mismatch triggers a full workspace reset.
- Generated outputs are cleaned while Git/MSBuild caches are retained.
- Version rules support exact semantic-like tags and build-number revision for untagged commits.
- The pipeline captures:
  - `FILE_VERSION`
  - `INFORMATIONAL_VERSION`
  - current/source tag
  - previous/ancestor tag
  - short commit SHA
  - exact-tag flag
- A separate `xbank.cicd` repository on branch `config-setup` supplies scripts and environment configuration.

Target decision:

- Move version derivation into a deterministic script committed/versioned independently of Jenkins Groovy.
- Preserve exact current rules until a deliberate ADR changes them.
- Do not couple an arbitrary `CUSTOM_BRANCH` to Production without an explicit policy.

### 2. Build & Test

Current build command uses `dotnet publish` with:

- Release configuration;
- optional `win-x64` / `linux-x64` RuntimeIdentifier;
- optional self-contained publishing;
- `Version`, `FileVersion`, `InformationalVersion`;
- `ContinuousIntegrationBuild=true`;
- `EnvironmentName` MSBuild property.

Tests currently run only when `RUN_TESTS=true` and execute:

`dotnet test <project> -c Release --no-build /clp:ErrorsOnly`

Target decision:

- Build and test become separate GitLab jobs where practical.
- For protected release flows, required tests should be policy-driven rather than an operator-disable checkbox.
- Maintain a compatibility comparison against Jenkins artifacts during migration.

### 3. Release Notes & Jira

Current stage has two distinct responsibilities that must be separated:

1. Read Git/Jira context and generate `ReleaseNotes.html`.
2. Call Jira REST API to create a release/fix version in project `WEPODDEP`.

The Jira version name is generated from the Persian calendar quarter, project name and FileVersion.

Target decision:

- Release-note generation is a build/release metadata concern and can run in GitLab CI / Release Note Service.
- Jira writes must not be hidden inside a report-generation stage. Expose them as an explicit, audited release workflow action.
- Agent Phase 1 should receive read-only Jira tools; Jira mutation is not part of the initial read-only Agent pilot.

### 4. Configuration Merge & Quality Gate

Current behavior is substantial and should not be reimplemented casually.

The pipeline:

- searches environment override JSON files;
- matches them to Base files by filename;
- batches merge work into one Python process;
- generates per-file JSON reports plus batch summary;
- classifies `SAFE`, `REVIEW`, and `FATAL`;
- synthesizes REVIEW events for conditions such as:
  - missing config directory;
  - no override files;
  - no matching Base file;
  - ambiguous filename matches;
  - multiple overrides targeting one Base file;
- produces `config-merge-summary.txt`;
- produces `config-merge-review.txt`;
- produces an aggregated HTML visual diff;
- stops the pipeline if any FATAL result exists.

Target decision:

- Preserve the current Python merge engine initially.
- Define a stable machine-readable quality-gate contract independent of Jenkins.
- Keep HTML as a human view, not the source of truth.
- Regression-test known special merge policies before changing implementation.

### 5. Configuration Review Approval

Current behavior:

- Approval is required only when REVIEW findings exist.
- Approval waits at most 45 minutes.
- Operator sees a URL to the visual diff plus counts/details.
- If `CONFIG_REVIEW_APPROVERS` is empty, standard Jenkins job permissions determine who can approve.
- Approval identity/time/report URL are archived in a text file.

Target decision:

- Do not reproduce Jenkins `input()` directly.
- Move approval semantics to GitLab protected/manual approval or the Control Plane.
- Preserve approver identity, timestamp, reviewed release ID and immutable evidence link.

### 6. Packaging & Verification

Current packaging already performs several useful integrity checks:

- Production packaging removes non-production config files.
- `migrations` directory is copied when present.
- `version.txt` is retained for existing consumers.
- a root `version.json` is mandatory for new artifacts and contains version/project/environment/branch/commit/build timestamp metadata;
- primary assembly FileVersion must equal expected `FILE_VERSION`;
- final ZIP is opened again and root `version.json` is verified;
- SHA-256 is calculated for the generated ZIP;
- generated ZIP is archived/fingerprinted in Jenkins;
- an HTML release-artifact download/report page is generated.

Target decision:

Preserve these checks, then extend the package into the target Release Bundle:

- `manifest.json` (versioned schema)
- `deployment-plan.json`
- `checksums.sha256`
- `signature.sig`
- release/config reports
- service artifacts

The current root `version.json` remains a compatibility input for Deployment Agent until its contract is deliberately changed.

### 7. FTP Publish

Current stage sends all workspace `*.zip` files to FTP remote directory `/deploy` using Jenkins FTP configuration `Fanapsoft`.

Target decision:

- FTP remains the artifact transport across the isolation boundary.
- Move publishing to a dedicated GitLab release runner.
- Do not treat successful FTP upload as proof that Production accepted, validated or deployed the release.
- Define an upload-completion convention so a partially transferred file can never be considered a ready release.

### 8. Deploy with Agent

Current optional behavior:

- blocked for `Production` because the configured Deployment Agent URL targets api-dev;
- maps selected Jenkins project name to a Deployment Agent project name;
- reads Jenkins Secret Text credential `deploy-agent-totp-secret`;
- generates a six-digit TOTP locally;
- performs a synchronous multipart HTTP POST containing the ZIP;
- expects `status=success` and exact version match.

This synchronous request is directly related to the current usability problem for larger release ZIPs: the CI/request path has no durable job lifecycle, granular progress or robust timeout semantics.

Target decision:

- Remove deployment execution from CI.
- Deployment Agent becomes a job-based Production Deployment Executor / Controller capability.
- Target API contract should expose at minimum:
  - prepare/import
  - start
  - status
  - step progress
  - timeout/failure reason
  - rollback
- Production execution remains locally human-gated in Phase 1.

## Current helper functions / embedded scripts

The Jenkinsfile embeds significant application logic that must be extracted from Groovy during migration:

| Helper | Responsibility | Target |
|---|---|---|
| `cleanupGeneratedWorkspace()` | Remove generated deployment/report files | GitLab job cleanup/script |
| `buildDotnet()` | Publish .NET project with version/runtime properties | Versioned build script / GitLab CI template |
| `publishReleaseArtifactReport()` | HTML download/report page | Operations Portal / CI report artifact |
| `updateJiraVersion()` | Create Jira version through REST API | Explicit Release Service / Jira tool |
| `deployWithAgent()` | Generate TOTP and synchronously deploy ZIP | REMOVE FROM CI; Production Controller |
| `describeReviewDecision()` | Human-readable config merge decision text | Configuration Service/reporting |
| `runConfigMergeQualityGate()` | Orchestrate config matching, batching, reporting and gate | Configuration Service / GitLab CI |
| `processDeployment()` | Prepare package, inject metadata, verify DLL/version.json, ZIP | Release Bundle builder |

## Current credential and managed-config dependencies

No secret values belong in this repository. The current Jenkins pipeline references these logical identities/configurations:

| Jenkins identifier | Current use | Migration target |
|---|---|---|
| `Jenkins_PAT` | Clone application and `xbank.cicd` repositories | GitLab runner/job token or least-privilege deploy token |
| `jira-basic-auth` | Generate Jira-aware notes and create Jira versions | Separate read and write identities/scopes |
| `deploy-agent-totp-secret` | Authenticate synchronous Deployment Agent request | Remove from CI; Production-side deployment auth redesign |
| Managed file `a0e9d41b-250f-45b9-810b-00b6f89ec286` | Supplies `NuGet.config` | GitLab CI protected file/package-source configuration |
| FTP config `Fanapsoft` | Publish ZIP to `/deploy` | Dedicated GitLab release-runner FTP identity |

## Current artifacts and reports

The Jenkins pipeline currently retains or may retain:

- release ZIP artifact(s);
- `ReleaseNotes.html`;
- `config-merge-reports/**/*`;
- `config-merge-summary.txt`;
- `config-merge-review.txt`;
- `config-merge-approval.txt`;
- Release Artifact HTML/CSS report;
- root `version.json` inside each new ZIP;
- `version.txt` in publish output for compatibility.

During migration, none of these should disappear accidentally. Each must be intentionally preserved, replaced or deprecated.

## Important architecture findings from the live Jenkinsfile

1. **The pipeline is currently an orchestrator, policy engine, report generator and deployment client at the same time.** The target architecture must split these responsibilities.
2. **Jira access is both read and write today.** Future Agent read-only access must therefore use a different identity/scope from release automation that writes Jira versions.
3. **Configuration validation is already mature enough to treat as a product capability**, not a throwaway script.
4. **Packaging already performs useful integrity validation**, so migration should extend it with signing rather than replace it from scratch.
5. **FTP success is not deployment success.** Telemetry through the Production → relay path is required to close the loop.
6. **Direct synchronous Deployment Agent calls from CI should be retired.** This responsibility moves to the Production Controller and an asynchronous job contract.
7. **Production deploy through the current Agent is already explicitly blocked by this Jenkinsfile**, which aligns with the proposed human-gated Production architecture.

## Jenkins retirement criteria

Jenkins must not be removed merely because one GitLab run succeeds.

Minimum retirement criteria:

1. GitLab reproduces or intentionally improves the current FileVersion and metadata rules.
2. Build outputs are equivalent or differences are explicitly approved.
3. Required tests are enforced.
4. Configuration merge/gate results are regression-tested against the current pipeline.
5. Release notes and required Jira workflow are preserved through explicit services/tools.
6. New Release Bundle contains equivalent version evidence plus checksums/signature.
7. FTP publishing from the dedicated release runner is proven.
8. Production deployment and rollback no longer depend on Jenkins.
9. At least two real releases are compared between Jenkins and GitLab paths.
10. A documented rollback/fallback window exists before Jenkins shutdown.

## ROP-005 status

`ROP-005 — List Jenkins jobs/stages and classify Keep / Migrate / Delete`: **COMPLETE for the supplied unified pipeline.**

Follow-up implementation and environment verification belong to Week 2 migration work, not Day 1 inventory.

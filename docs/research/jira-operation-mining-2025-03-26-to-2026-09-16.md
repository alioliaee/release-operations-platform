# Jira Operation Mining Baseline (2025-03-26 to 2026-09-16)

Status: Product-discovery baseline — 2026-09-16

## Purpose

This analysis uses the team's recent Jira workload to identify repeated operational intents that should become first-class capabilities of the Release & Operations Platform.

The raw Jira export is intentionally **not committed** to this repository. It contains operational issue metadata and user-identifying content that is not needed for the product model.

## Source and scope

Source export reviewed locally:

`Dotin JIRA 2026-09-16T18_52_37+0330.csv`

Coverage:

- 877 issues total.
- 651 issues assigned to `m.oliaee`.
- Created-date range: 2025-03-26 through 2026-09-16.
- Primary input used for mining: Jira `Summary`.
- Issue descriptions and comments were not required for this first product-discovery pass.

## Method

The analysis is intentionally based on **operational intent**, not Jira component/project labels.

Each issue is assigned one primary capability/operation when the summary provides enough signal. Examples include:

- patch/release/hotfix deployment;
- claim/panel/service access;
- feature/config/parameter changes;
- FAQ/resource/content/hash operations;
- controlled data insert/update/delete/query;
- route/endpoint/rate-limit changes;
- token/signature operations;
- queue/event operations;
- log/monitoring changes.

This is a heuristic product-mining baseline, not a compliance classification. It is suitable for capability prioritization and backlog design; ambiguous individual tickets should still be reviewed when implementing a concrete workflow.

Classification coverage:

- personal workload: 633 / 651 = **97.2%**;
- all-team workload: 839 / 877 = **95.7%**.

## Capability distribution

| Capability | Personal workload | All team | Product interpretation |
|---|---:|---:|---|
| ReleaseOps | 154 | 231 | Core release/deployment capability |
| IAM / AccessOps | 145 | 192 | First-class access workflow domain |
| ConfigOps | 115 | 130 | High-ROI controlled configuration domain |
| Content / AssetOps | 85 | 103 | Resource/content/hash orchestration |
| DataOps | 49 | 60 | Controlled, template-based data operations |
| IntegrationOps | 34 | 44 | Route/endpoint/rate-limit/service catalog operations |
| OAuth / Token / Secret Ops | 18 | 24 | Security-sensitive brokered operations |
| ObservabilityOps | 11 | 19 | Logging/monitoring actions |
| MessagingOps | 8 | 11 | Queue/event/RabbitMQ operations |
| Health / Validation | 4 | 8 | Verification/smoke/health actions |
| JobOps | 3 | 4 | Scheduler/job control |
| CampaignOps | 3 | 8 | Generic business-operation provider candidate |
| SecurityOps | 2 | 3 | Low-volume, high-risk controlled actions |
| Platform Tooling | 2 | 2 | Automation/platform maintenance |

The three dominant families — ReleaseOps, IAM/AccessOps and ConfigOps — account for 414 of the 651 classified/personal-workload issues, or roughly 64% of the complete personal Jira workload.

## Top repeated operation intents

The following list uses a single primary intent per issue to avoid double-counting.

| # | Canonical operation candidate | Personal | All team | Capability |
|---:|---|---:|---:|---|
| 1 | `DeployPatch` | 87 | 107 | ReleaseOps |
| 2 | `DeployRelease` | 67 | 115 | ReleaseOps |
| 3 | `ToggleFeature` | 53 | 56 | ConfigOps |
| 4 | `GrantPanelAccess` | 36 | 44 | AccessOps |
| 5 | `GrantClaim` | 35 | 48 | AccessOps |
| 6 | `UpdateFAQ` | 35 | 43 | AssetOps |
| 7 | `ChangeAccess` | 34 | 41 | AccessOps |
| 8 | `SetConfigValue` | 31 | 39 | ConfigOps |
| 9 | `UpsertResource` | 22 | 29 | AssetOps |
| 10 | `UpdateData` | 16 | 18 | DataOps |
| 11 | `CreateClaimOrScope` | 15 | 16 | AccessOps |
| 12 | `SetBusinessParameter` | 15 | 15 | ConfigOps |
| 13 | `GrantServiceAccess` | 13 | 29 | AccessOps |
| 14 | `DefineConfigKey` | 12 | 14 | ConfigOps |
| 15 | `ChangeEndpointOrTimeout` | 11 | 15 | IntegrationOps |
| 16 | `UpdateWebsiteContent` | 10 | 11 | AssetOps |
| 17 | `InsertData` | 10 | 11 | DataOps |
| 18 | `ToggleLogging` | 10 | 11 | ObservabilityOps |
| 19 | `ManageOAuthClient` | 9 | 10 | OAuthOps |
| 20 | `ManageServiceCatalogEntry` | 9 | 12 | IntegrationOps |
| 21 | `ChangeRateLimit` | 9 | 12 | IntegrationOps |
| 22 | `UpdateLegalTextOrNotification` | 9 | 10 | AssetOps |
| 23 | `GenerateOrUpdateAssetHash` | 8 | 8 | AssetOps |
| 24 | `DeleteData` | 7 | 7 | DataOps |
| 25 | `QueryOrExportData` | 7 | 15 | DataOps |
| 26 | `GenerateTokenOrSignature` | 6 | 10 | OAuth/SecretOps |
| 27 | `ChangeRoute` | 5 | 5 | IntegrationOps |
| 28 | `RevokeAccess` | 5 | 5 | AccessOps |
| 29 | `SchemaOrIndexChange` | 5 | 5 | DataOps |
| 30 | `PurgeQueueOrEvent` | 5 | 7 | MessagingOps |

`DeployHotfix` also appears repeatedly across the team and should remain a distinct ReleaseOps policy lane even though it does not rank as highly in the personal-workload top 30.

## Product conclusion

The workload supports a platform centered on:

```text
Catalog -> Workflow -> Controlled Execution
```

The product should not become thirty separate tools. Repeated intents should be registered as typed operations executed through domain-specific providers under a common policy, approval, audit and evidence model.

The mining result supports these priority groups:

- P0: operation model, catalog, ReleaseOps, Jira intake, policy/approval/audit.
- P1: ConfigOps integration/productization, AccessOps, authenticated portal/API integration.
- P2: AssetOps, DataOps, IntegrationOps.
- P3: MessagingOps, ObservabilityOps, JobOps, OAuth/SecretOps, Security/Health providers.

See:

- `docs/architecture/operations-capability-map.md`
- `docs/architecture/operation-domain-model.md`
- `docs/planning/operations-capability-backlog.md`
- `docs/adr/ADR-006-typed-operation-control-plane.md`

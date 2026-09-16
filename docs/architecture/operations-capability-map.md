# Operations Capability Map

Status: Accepted product-capability baseline — 2026-09-16

## 1. Purpose

The Release & Operations Platform is broader than deployment automation.

Jira workload mining shows that release/deployment, access management and configuration changes dominate the operational workload, with recurring data, asset, integration, messaging and observability actions behind them.

The platform therefore adopts this product model:

```text
Catalog -> Workflow -> Controlled Execution
```

This document extends the product capability map without changing the frozen Phase 1 Production trust boundary in `target-architecture-v1.md`.

## 2. Non-negotiable boundaries inherited from Phase 1

- Production execution remains deterministic and human-gated.
- Production uses a strict four-eyes rule: requester and approver are two different humans.
- AI has no direct Production route or Production credentials.
- AI may plan, explain and prepare typed operations; it is not the execution authority.
- Arbitrary shell and arbitrary SQL are not platform operations.
- Internal Messenger/WSS is read-only in Phase 1. State-changing Messenger approval requires a separate ADR/security review.
- Secrets are referenced through approved credential mechanisms; secret values are not operation payloads, audit payloads or AI context.
- Existing Production isolation and artifact/telemetry channel separation remain unchanged.

## 3. Control-plane capability stack

```text
Jira / Portal / API
        |
        v
Operations Intake
        |
        v
Intent + Parameter Normalization
        |
        v
Operation Catalog
        |
        +-------------------+
        |                   |
        v                   v
Policy / Risk Engine    Service & Environment Catalog
        |                   |
        +---------+---------+
                  |
                  v
           Approval Engine
                  |
                  v
          Execution Router
                  |
     +------------+------------+------------------+
     |            |            |                  |
     v            v            v                  v
 ReleaseOps    ConfigOps    AccessOps        Other Providers
     |            |            |       Data/Asset/Integration/...
     +------------+------------+------------------+
                  |
                  v
        Evidence + Event/Audit Store
                  |
        +---------+----------+
        |                    |
        v                    v
 Operations Portal     Read-only AI / Messenger
```

Internal Messenger is an interaction channel, not an execution path. In Phase 1 it consumes authorized read models and notifications only.

## 4. Core platform capabilities

### 4.1 Operation Catalog

Owns canonical operation definitions such as:

- `DeployRelease`
- `DeployPatch`
- `DeployHotfix`
- `ToggleFeature`
- `SetConfigValue`
- `GrantClaim`
- `GrantPanelAccess`
- `RevokeAccess`
- `UpdateFAQ`
- `UpsertResource`
- `InsertData`
- `UpdateData`
- `DeleteData`
- `QueryOrExportData`
- `ChangeRoute`
- `ChangeRateLimit`
- `PurgeQueueOrEvent`
- `ToggleLogging`

Each operation definition declares:

- input schema;
- allowed target types;
- allowed environments;
- default risk;
- approval policy;
- dry-run/preview behavior;
- idempotency behavior;
- execution provider;
- verification rules;
- rollback/compensation support;
- evidence requirements.

### 4.2 Service & Environment Catalog

Provides canonical identity for:

- service/application;
- environment;
- repository;
- artifact/release identity;
- deployment target;
- configuration target;
- operational owners;
- health checks;
- dependencies;
- provider bindings.

This avoids every domain inventing its own names for `xbank`, `oauth`, `coffer`, environments and targets.

### 4.3 Operations Intake

Initial intake channels:

- Operations Portal;
- authenticated API;
- Jira adapter.

Read-only interaction channels:

- AI Agent tools;
- Internal Messenger/WSS.

Jira intake should normalize repeated task summaries into candidate typed operations, but the resulting operation must still pass server-side validation, authorization and policy.

### 4.4 Policy, Risk & Approval

Common rules belong in the platform rather than in individual scripts.

Examples:

- Production always requires two distinct human identities for request and approval.
- Approval is bound to immutable reviewed plan/payload hashes.
- Config mutation is release-correlated by default.
- Out-of-release config mutation is permitted only as an `EMERGENCY_CHANGE` with its required reference and later reconciliation.
- destructive operations such as queue purge/data delete require higher policy levels.
- service identities execute; they do not satisfy the Production human approver requirement.

### 4.5 Execution Router / Provider Contract

The Control Plane routes a validated, approved operation to a typed provider.

A provider exposes named capabilities; it does not expose arbitrary command execution.

Examples:

- Deployment Agent / Production Controller -> ReleaseOps execution provider.
- ServiceStore Configuration Management -> ConfigOps provider.
- future IAM APIs -> AccessOps provider.
- approved DB procedures/templates -> DataOps provider.
- RabbitMQ management adapter -> MessagingOps provider.

### 4.6 Evidence, Events & Audit

Every state-changing operation must produce durable evidence:

- request identity/source;
- normalized inputs;
- validation/plan result;
- policy decision;
- approval evidence;
- immutable plan/payload hash;
- execution events;
- verification result;
- rollback/compensation result where applicable;
- external references such as Jira/release/emergency-change IDs.

## 5. Domain capability map

| Capability | Current position | Direction |
|---|---|---|
| ReleaseOps | Core architecture + active Deployment Agent work | Reuse durable deployment jobs as provider execution; do not rebuild inside Control Plane |
| ConfigOps | Four-eyes + Release/Emergency Change approval workflow implemented in `components/configuration_management/` | Adapt into shared typed operation lifecycle; keep current hash/approval protections |
| AccessOps / IAM | Product gap, strongly justified by Jira volume | Workflow/provider over existing IAM/claim/panel APIs; do not become an identity provider |
| AssetOps | Product gap | Orchestrate FAQ/resource/content/hash providers; do not build a general CMS unless separately justified |
| DataOps | Product gap | Template/procedure-based operations with preview, affected-row evidence and policy; no arbitrary SQL |
| IntegrationOps | Product gap | Route/endpoint/timeout/rate-limit/service-catalog operations |
| MessagingOps | Product gap | Inspect/purge/retry/health typed operations; destructive actions require strong approval |
| ObservabilityOps | Product gap | Controlled temporary logging/diagnostic actions with expiry where possible |
| JobOps | Product gap | Run/enable/disable/reschedule typed scheduler operations |
| OAuth / SecretOps | Product gap | Broker workflows; never turn Control Plane storage into a secret store |
| Health / SecurityOps | Product gap | Verification and narrowly-scoped hardening actions |

## 6. Existing tool disposition

| Existing tool/system | Target role |
|---|---|
| `deploymentAgent` | ReleaseOps execution provider / implementation source for Production Controller behavior |
| ServiceStore config editor logic | Already extracted into ConfigOps component; legacy UI is not the platform architecture |
| Jenkins | Migration source only; responsibilities move to GitLab CI + Control Plane |
| GitLab CI | Build/test/release preparation/package/sign/publish |
| Jira | Work context + operations intake/correlation; not execution authority |
| Internal Messenger/WSS | Read-only Agent interaction/notifications in Phase 1 |
| AI Operations Agent | Planner/explainer using typed tools; never direct Production executor |
| FTP | Artifact transport only; never readiness/trust source |

## 7. Capability ownership principle

The platform should **orchestrate domain systems rather than reimplement them**.

Examples:

- AccessOps should call IAM/authorization APIs rather than become the identity provider.
- AssetOps should call the owning content/resource provider rather than become a CMS.
- DataOps should invoke approved templates/procedures rather than expose a SQL console.
- MessagingOps should call narrow RabbitMQ management operations rather than expose generic admin credentials.

This keeps the Control Plane authoritative for workflow, policy, approval and evidence while domain systems remain authoritative for their own data and execution semantics.

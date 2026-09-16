# Operations Capability Backlog

Status: Product backlog baseline from Jira operation mining — 2026-09-16

## 1. How to use this backlog

This file extends the existing Phase 1 roadmap. It does **not** renumber or replace existing `ROP-xxx` tasks such as ROP-001..009 or the Messenger workstream ROP-120..124.

To avoid collisions, this document uses local planning IDs (`CAP-*`). When an item is scheduled into the dated project plan or Jira, map it to the appropriate canonical ROP/Jira key.

Priorities:

- P0 — platform foundation / required for safe scaling;
- P1 — next highest workload reduction;
- P2 — valuable domain expansion;
- P3 — later provider expansion/hardening.

## 2. Epic summary

| Epic | Priority | Capability | Outcome |
|---|---|---|---|
| CAP-EP01 | P0 | Typed Operation Core | Common request/plan/approval/execution/evidence lifecycle |
| CAP-EP02 | P0 | Service & Environment Catalog | Canonical targets and ownership/provider bindings |
| CAP-EP03 | P0 | ReleaseOps Integration | Control Plane orchestrates existing durable deployment execution |
| CAP-EP04 | P0 | Jira Operations Intake | Jira context can produce validated candidate operations |
| CAP-EP05 | P0 | Policy / Approval / Audit | Four-eyes, risk policies, approval hashes and evidence |
| CAP-EP06 | P1 | ConfigOps Productization | Reuse current component behind Portal/API and generic operation model |
| CAP-EP07 | P1 | AccessOps / IAM | Grant/revoke/temporary access through typed providers |
| CAP-EP08 | P1 | Portal Operations UX | One consistent experience for preview/approve/execute/history |
| CAP-EP09 | P2 | AssetOps | FAQ/resource/content/hash workflows through owning providers |
| CAP-EP10 | P2 | Controlled DataOps | Template-based DB/data operations with preview and evidence |
| CAP-EP11 | P2 | IntegrationOps | Route/endpoint/timeout/rate-limit/catalog changes |
| CAP-EP12 | P3 | MessagingOps | Queue/event inspect/purge/retry/health operations |
| CAP-EP13 | P3 | ObservabilityOps | Controlled logging/diagnostics actions |
| CAP-EP14 | P3 | JobOps | Run/enable/disable/reschedule job operations |
| CAP-EP15 | P3 | OAuth / SecretOps | Brokered token/signature/client workflows without secret sprawl |
| CAP-EP16 | P3 | Health / SecurityOps | Narrow verification/hardening providers |
| CAP-EP17 | P1/P3 | AI Operation Planning | Candidate intent extraction first; state-changing autonomy is not in Phase 1 |

## 3. Detailed stories

### CAP-EP01 — Typed Operation Core (P0)

- **CAP-001** Define and version `OperationDefinition` schema.
- **CAP-002** Implement persistent `OperationRequest` aggregate and state machine.
- **CAP-003** Implement immutable `OperationPlan` + canonical `plan_hash`.
- **CAP-004** Define typed `ChangeReference` (`RELEASE`, `EMERGENCY_CHANGE`, Jira/incident correlation).
- **CAP-005** Implement provider registry/router contract.
- **CAP-006** Implement operation idempotency and correlation rules.
- **CAP-007** Implement append-only operation events/evidence contract.
- **CAP-008** Expose initial preview/request/status/events application API.

Definition of done:

- no generic command execution;
- operation lifecycle is durable;
- retries cannot duplicate completed mutations;
- provider-specific job IDs can be correlated back to operation IDs.

### CAP-EP02 — Service & Environment Catalog (P0)

- **CAP-010** Define canonical service/application identity.
- **CAP-011** Define environment and protected-environment metadata.
- **CAP-012** Map repositories, artifacts, deployment targets and config targets.
- **CAP-013** Add owner/dependency/health-check metadata.
- **CAP-014** Add provider bindings per service/environment/capability.
- **CAP-015** Import existing Deployment Agent project mappings without duplicating them manually.

Definition of done:

- ReleaseOps and ConfigOps resolve the same canonical service/environment IDs;
- aliases are normalized centrally;
- target ownership/provider binding is auditable.

### CAP-EP03 — ReleaseOps Integration (P0)

Do not rewrite durable deployment jobs in the Control Plane.

- **CAP-020** Create ReleaseOps provider adapter over Deployment Agent/Production Controller contract.
- **CAP-021** Map `DeployRelease`, `DeployPatch`, `DeployHotfix` to typed policy lanes.
- **CAP-022** Correlate Control Plane operation ID, release ID and provider `jobId`.
- **CAP-023** Normalize provider events/stages into operation events without losing provider detail.
- **CAP-024** Bind release approval to immutable release/plan identity.
- **CAP-025** Surface health/rollback evidence in operation history.

Definition of done:

- deployment execution stays deterministic in the provider;
- CI never becomes the Production executor;
- operation history shows end-to-end release + deployment correlation.

### CAP-EP04 — Jira Operations Intake (P0)

- **CAP-030** Define Jira read adapter using non-personal identity.
- **CAP-031** Normalize issue key, summary, requester/context and links into intake context.
- **CAP-032** Implement deterministic/AI-assisted candidate intent extraction.
- **CAP-033** Resolve service/environment/operation aliases through catalogs.
- **CAP-034** Require human review when confidence/required parameters are insufficient.
- **CAP-035** Link created operation back to Jira without making Jira an execution authority.
- **CAP-036** Define safe write-back scope before enabling Jira mutation.

Definition of done:

- Jira text can become a validated **candidate** typed operation;
- no Jira summary can directly execute Production;
- raw credentials and sensitive payloads never enter AI context.

### CAP-EP05 — Policy / Approval / Audit (P0)

- **CAP-040** Encode Production four-eyes invariant: requester != approver, both human.
- **CAP-041** Bind approvals to `plan_hash`.
- **CAP-042** Add risk classes for destructive/sensitive operations.
- **CAP-043** Add policy snapshots to operation evidence.
- **CAP-044** Add approval/rejection reason and immutable audit trail.
- **CAP-045** Add emergency-change reference policy.
- **CAP-046** Enforce re-approval after any material plan/input change.

Definition of done:

- service/AI identity cannot satisfy Production approval;
- stale or mutated plans cannot reuse approval;
- policy decision can be reconstructed from evidence.

### CAP-EP06 — ConfigOps Productization (P1)

Reuse `components/configuration_management/`.

- **CAP-050** Add application adapter from ConfigOps to generic Operation Core.
- **CAP-051** Expose preview/apply through authenticated Portal/API host wiring.
- **CAP-052** Derive actor identity server-side from the Control Plane authentication layer.
- **CAP-053** Map existing server-side approval records into generic operation evidence.
- **CAP-054** Map existing `release_id` / `emergency_change_id` semantics into the generic typed change-reference/evidence model without rewriting the current workflow.
- **CAP-055** Preserve the already-enforced Production rule: requester and approver are distinct humans.
- **CAP-056** Preserve the already-supported Emergency Change path and add later release-baseline reconciliation.
- **CAP-057** Replace/wrap local SQLite workflow/audit persistence with the shared Control Plane store when selected.
- **CAP-058** Add schema/sensitivity metadata where configuration schemas are known.

Definition of done:

- existing preview/baseline/approval-hash/four-eyes protections remain intact;
- existing release/emergency reference support remains intact;
- no rewrite of proven ConfigOps core is required;
- emergency changes are explicit, auditable and later reconciled.

### CAP-EP07 — AccessOps / IAM (P1)

Canonical initial operations:

`GrantPanelAccess`, `GrantClaim`, `GrantServiceAccess`, `CreateClaimOrScope`, `RevokeAccess`, `ChangeAccess`.

- **CAP-060** Inventory existing IAM/claim/panel provider APIs.
- **CAP-061** Define subject/resource/permission/environment access model.
- **CAP-062** Add grant/revoke provider contract.
- **CAP-063** Add temporary access with explicit expiry.
- **CAP-064** Add automatic revoke/expiry worker where provider supports it.
- **CAP-065** Add bulk request preview and evidence.
- **CAP-066** Add high-risk Production approval policy.
- **CAP-067** Record effective access result after execution.

Non-goal: the platform does not become the identity provider.

### CAP-EP08 — Portal Operations UX (P1)

- **CAP-070** Unified operation preview page.
- **CAP-071** Plan/diff/effect review view.
- **CAP-072** Approval/rejection UI with identity enforcement.
- **CAP-073** Execution timeline and provider-event view.
- **CAP-074** Verification/rollback/evidence view.
- **CAP-075** Search/filter by Jira, release, service, environment, actor and operation type.

### Existing Messenger workstream — no duplicate epic

Existing ROP-120..124 already cover the Phase 1 WSS Messenger pilot.

Do **not** duplicate those tasks here.

Capability-map rule:

- Messenger remains read-only in Phase 1.
- Future state-changing Messenger approval must be introduced through a separate ADR/security review after identity/replay/audit guarantees are proven.

### CAP-EP09 — AssetOps (P2)

- **CAP-080** Inventory owning APIs for FAQ/resource/content/hash operations.
- **CAP-081** Implement `UpdateFAQ` typed operation.
- **CAP-082** Implement `UpsertResource`.
- **CAP-083** Implement `UpdateWebsiteContent` / legal-text provider.
- **CAP-084** Implement file/asset upload + provider hash lifecycle where required.
- **CAP-085** Add modify/delete/idempotency behavior for asset workflows.

Non-goal: do not build a full CMS unless a separate product requirement justifies it.

### CAP-EP10 — Controlled DataOps (P2)

- **CAP-090** Define operation-template registry.
- **CAP-091** Support parameter validation and dry-run/preview.
- **CAP-092** Report expected/affected row counts.
- **CAP-093** Implement approved `InsertData` templates.
- **CAP-094** Implement approved `UpdateData` templates.
- **CAP-095** Implement approved `DeleteData` templates with elevated policy.
- **CAP-096** Implement read-only `QueryOrExportData` templates.
- **CAP-097** Separate schema/migration execution identity from read/check identity.
- **CAP-098** Add post-execution verification and evidence.

Hard rule: no arbitrary SQL textbox or AI-generated SQL execution path in Production.

### CAP-EP11 — IntegrationOps (P2)

- **CAP-100** `ChangeRoute`
- **CAP-101** `ChangeEndpointOrTimeout`
- **CAP-102** `ChangeRateLimit`
- **CAP-103** `ManageServiceCatalogEntry`
- **CAP-104** Preview effective routing/integration diff before apply.
- **CAP-105** Add rollback/previous-value evidence where provider supports it.

### CAP-EP12 — MessagingOps (P3)

- **CAP-110** Read-only queue/exchange/consumer inspection.
- **CAP-111** Queue/event health diagnostics.
- **CAP-112** `PurgeQueueOrEvent` with destructive-operation policy.
- **CAP-113** Retry/replay operations only where semantics are explicitly defined.
- **CAP-114** Evidence: before/after counts and provider result.

No arbitrary RabbitMQ admin console credential is exposed through AI/tooling.

### CAP-EP13 — ObservabilityOps (P3)

- **CAP-130** `ToggleLogging` with explicit service/environment scope.
- **CAP-131** Prefer auto-expiry for temporary verbose logging.
- **CAP-132** Capture previous/effective logging state.
- **CAP-133** Add read-only diagnostic links/correlation to Elastic/Kibana where allowed.

### CAP-EP14 — JobOps (P3)

- **CAP-140** Run named job now.
- **CAP-141** Enable/disable named job.
- **CAP-142** Reschedule approved job.
- **CAP-143** Expose last run/result and post-change verification.
- **CAP-144** Prevent generic command/script execution disguised as a job operation.

### CAP-EP15 — OAuth / SecretOps (P3)

- **CAP-150** Inventory provider-owned OAuth/token/signature workflows.
- **CAP-151** Add typed client metadata operations without exposing client secrets.
- **CAP-152** Add signature/token generation broker only where policy allows.
- **CAP-153** Represent credentials by secret reference/handle.
- **CAP-154** Ensure evidence proves action/result without logging secret material.

### CAP-EP16 — Health / SecurityOps (P3)

- **CAP-160** Named health/smoke validation operations.
- **CAP-161** Narrow hardening checks/actions with explicit provider contracts.
- **CAP-162** Separate read diagnostics from state-changing security operations.

### CAP-EP17 — AI Operation Planning

Phase 1:

- **CAP-170** Read operation/release/config/deployment history through typed tools.
- **CAP-171** Explain failures/readiness using sanitized evidence.
- **CAP-172** Produce candidate operation type + extracted parameters from Jira/user language.
- **CAP-173** Require deterministic validation/catalog resolution before candidate acceptance.

Later, separately governed:

- proposal of state-changing operations may be allowed, but AI never becomes the policy, approval or Production credential boundary.

## 4. Suggested implementation order

```text
Operation Core
   + Service/Environment Catalog
   + Policy/Approval/Audit
        |
        +--> ReleaseOps adapter
        +--> Jira intake
        +--> ConfigOps adapter
        +--> Portal UX
        |
        +--> AccessOps
        |
        +--> AssetOps / DataOps / IntegrationOps
        |
        +--> Messaging / Observability / Job / Secret / Security providers
```

The existing Messenger ROP-120..124 workstream remains parallel and dependent on the read-only Tool Gateway/Agent foundations.

## 5. Backlog governance

Before implementing any new domain provider:

1. Confirm the authoritative external system/API.
2. Define typed inputs and targets.
3. Define risk and approval policy.
4. Define preview/dry-run behavior.
5. Define idempotency/concurrency behavior.
6. Define verification and evidence.
7. Define rollback/compensation where possible.
8. Define least-privilege execution identity.
9. Add contract tests.
10. Add runbook/operational ownership.

A provider is not production-ready merely because its API call succeeds.

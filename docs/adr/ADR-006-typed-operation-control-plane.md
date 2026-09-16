# ADR-006: Typed Operation Control Plane

## Status

Accepted by project owner

## Date

2026-09-16

## Context

The Release & Operations Platform began from release/deployment automation, configuration management and a bounded AI operations concept.

A Jira workload review covering 877 issues from 2025-03-26 through 2026-09-16 showed repeated operational families far beyond deployment. ReleaseOps, AccessOps and ConfigOps dominate the workload, with recurring AssetOps, DataOps, IntegrationOps, MessagingOps and ObservabilityOps.

Building a separate mini-application or script for each repeated intent would recreate the same tool fragmentation the platform is intended to remove.

At the same time, a generic "run any command/SQL" executor would violate the Phase 1 security architecture and Production isolation model.

## Decision

Adopt a **typed operation control plane**.

The platform's central product model is:

```text
Catalog -> Workflow -> Controlled Execution
```

Repeated operational intents are represented as versioned typed operations with schemas, targets, risk policy, approval requirements, immutable plans/hashes, provider bindings, verification and evidence requirements.

The common lifecycle is:

```text
Request -> Validate -> Plan -> Approve -> Execute -> Verify -> Evidence -> Close
```

Execution remains domain-specific through narrow providers.

Examples:

- Deployment Agent / Production Controller -> ReleaseOps provider.
- ServiceStore Configuration Management -> ConfigOps provider.
- IAM APIs -> AccessOps provider.
- approved DB templates/procedures -> DataOps provider.
- RabbitMQ management adapter -> MessagingOps provider.

The Control Plane does not expose arbitrary shell, arbitrary SQL or unrestricted administrator credentials.

### Production approval rule

All state-changing Production operations require the platform's four-eyes rule unless a future architecture decision explicitly narrows the scope:

- requester is a human;
- approver is a different human;
- service identities perform approved execution only;
- AI/service identities do not satisfy human approval.

### Configuration governance rule

Production configuration changes use a Release reference on the normal path.

An out-of-release Production configuration change is allowed only as an explicit `EMERGENCY_CHANGE`, with its own governance reference/evidence and later reconciliation to the release baseline. The existing ConfigOps workflow already implements Release/Emergency references and strict Production four-eyes checks; the shared operation model must preserve those semantics rather than replace them.

### AI and Messenger rule

AI may classify, explain, plan and produce candidate typed operations, but it does not become the execution/authorization boundary.

The Internal Messenger/WSS Phase 1 integration remains read-only. This ADR does not authorize Messenger-based approval or execution. Enabling state-changing approval from Messenger still requires the separate ADR/security review already required by ADR-005.

## Alternatives Considered

### Option 1 — Keep separate scripts/tools per operational problem

**Advantages**

- fast local implementation;
- small initial scope per tool.

**Disadvantages**

- duplicated authentication, approval and audit;
- fragmented UX;
- inconsistent risk controls;
- repeated integration logic;
- difficult AI/tool integration;
- recreates operational islands.

### Option 2 — Generic remote command/SQL executor

**Advantages**

- superficially flexible;
- fewer provider implementations.

**Disadvantages**

- unacceptable privilege concentration;
- weak intent/policy semantics;
- difficult verification and rollback;
- unsafe AI integration;
- conflicts with existing Production isolation and least-privilege rules.

### Option 3 — One monolithic implementation containing all domain logic

**Advantages**

- one deployable codebase;
- simple early discovery.

**Disadvantages**

- domain-specific code becomes tightly coupled;
- difficult ownership/testing;
- encourages the Control Plane to become source-of-truth for systems it should only orchestrate.

### Selected — Typed core + domain providers

Provides one governance/lifecycle model while keeping execution authority and domain semantics behind narrow adapters/providers.

## Consequences

### Positive

- one audit/approval/evidence model across operational domains;
- safer AI/Jira intake because natural language becomes a candidate typed operation, not a command;
- existing tools can be reused behind providers;
- consistent Portal UX;
- easier policy enforcement;
- clear least-privilege service identities;
- gradual capability expansion without rebuilding the core.

### Negative / Trade-offs

- requires an operation catalog and provider contract;
- provider integrations still need domain-specific engineering;
- not every legacy task can be automated immediately;
- some domains need preview/rollback mechanisms before safe Production enablement.

### Risks

- an over-generic domain model could leak provider details or become cumbersome;
- an under-specified operation catalog could recreate arbitrary execution through loosely typed parameters;
- operation aliases/target names can drift without a canonical Service & Environment Catalog.

Mitigation: version operation definitions, validate schemas server-side and keep provider contracts narrow.

## Security Impact

This decision preserves and strengthens existing boundaries:

- no direct AI Production credentials;
- no arbitrary shell/SQL;
- Production four-eyes approval;
- approval bound to reviewed immutable plan/payload hashes;
- secret values excluded from operation/audit/AI payloads;
- provider identities are least-privilege and action-scoped;
- Messenger remains read-only in Phase 1.

The frozen Phase 1 Production topology and artifact/telemetry separation are unchanged.

## Operational Impact

The Control Plane must persist:

- operation requests;
- plan/version hashes;
- approvals;
- provider execution references;
- lifecycle events;
- verification and rollback/compensation evidence.

Existing durable deployment `jobId` values are provider execution references rather than replacements for Control Plane operation IDs.

Runbooks should be written per provider/capability, while common operation lifecycle/approval/audit behavior is documented once.

## Validation / Exit Criteria

- [ ] Operation definition schema exists and is versioned.
- [ ] OperationRequest lifecycle is durable and idempotent.
- [ ] Production four-eyes invariant is enforced by tests.
- [ ] Approval is invalidated after material plan/payload change.
- [ ] ReleaseOps can wrap existing durable deployment jobs without reimplementing them.
- [ ] ConfigOps can integrate without losing its current preview/baseline/approval-hash protections.
- [ ] Jira/AI input can create only candidate typed operations.
- [ ] No generic shell/SQL provider exists.
- [ ] Evidence can reconstruct request -> approval -> execution -> verification.
- [ ] Security/Ops review is obtained for each state-changing provider before Production enablement.

## Related Components

- `components/configuration_management/`
- Deployment Agent / future Production Controller provider
- Operations Portal / Tool Gateway
- Jira adapter
- AI Agent Runtime
- Internal Messenger adapter

## Related ADRs

- ADR-001 — GitLab CI target.
- ADR-002 — separate artifact and telemetry channels.
- ADR-003 — human-gated Production deployment.
- ADR-004 — AI has no direct Production access.
- ADR-005 — Internal Messenger Agent channel.

# Typed Operation Domain Model

Status: Accepted domain-model baseline — 2026-09-16

## 1. Purpose

The platform needs one lifecycle for many operational actions without collapsing them into an unsafe generic executor.

The shared lifecycle is:

```text
Request -> Validate -> Plan -> Approve -> Execute -> Verify -> Evidence -> Close
```

Domain providers remain responsible for execution semantics.

## 2. Core aggregates

### 2.1 `OperationDefinition`

A versioned catalog entry describing one canonical operation.

Suggested fields:

```text
operation_type
definition_version
capability
display_name
input_schema
target_types
allowed_environments
default_risk_level
approval_policy_id
provider_type
supports_preview
supports_dry_run
supports_rollback
supports_idempotency
verification_policy
evidence_policy
enabled
```

The operation type is stable; changes to schema/policy semantics increment `definition_version`.

### 2.2 `OperationRequest`

The primary lifecycle aggregate.

```text
operation_id
operation_type
definition_version

source                    # jira / portal / api / system
source_reference          # Jira key, portal request ID, etc.
correlation_id
idempotency_key

target_type
target_id
environment

parameters                # validated domain input; never raw secrets
requested_by
requested_at
reason

change_reference
risk_level
policy_snapshot

plan
plan_hash

approval_requirement
approvals

provider_binding

state
execution_attempts
verification_result
rollback_reference
evidence

created_at
updated_at
closed_at
```

`parameters` must conform to the operation definition's schema. Secret values must be represented by references/handles only when a provider requires credential material.

### 2.3 `ChangeReference`

A typed external governance reference.

```text
reference_type
reference_id
url_or_locator
metadata
```

Examples:

- `RELEASE`
- `CONFIG_CHANGE`
- `EMERGENCY_CHANGE`
- `JIRA`
- `INCIDENT`

Policy decides which reference type is sufficient.

For Production configuration mutation:

- release-correlated path: `RELEASE`;
- planned out-of-release path: approved `CONFIG_CHANGE`;
- emergency path: `EMERGENCY_CHANGE`;
- a plain Jira issue alone does not bypass approval or execution policy.

A configuration Merge Request changes the Git-backed source of truth. It does not by itself prove that the target environment has been updated; apply/verification remains a separate controlled operation.

### 2.4 `OperationPlan`

Immutable reviewed execution plan.

```text
plan_id
operation_id
provider_type
normalized_parameters
target_snapshot
expected_effects
risk_findings
preconditions
verification_steps
rollback_or_compensation
generated_at
plan_hash
```

Any material plan/input change invalidates existing approval and requires a new plan/approval.

### 2.5 `ApprovalRecord`

```text
approval_id
operation_id
approver_actor_id
approver_kind             # human
approved_plan_hash
decision                  # approved / rejected
method
reference
decided_at
```

Production invariant:

```text
requester.actor_id != approver.actor_id
requester.kind == human
approver.kind == human
```

A machine/service identity may execute an approved operation but does not satisfy Production human approver requirements.

### 2.6 `ExecutionAttempt`

```text
attempt_id
operation_id
provider_type
provider_operation_id
started_at
finished_at
status
failure_code
failure_message
retry_number
```

Provider-specific durable IDs — for example Deployment Agent `jobId` — are stored as `provider_operation_id`.

### 2.7 `OperationEvent`

Append-only lifecycle event.

```text
event_id
operation_id
correlation_id
event_type
stage
occurred_at
actor_or_provider
progress
message
structured_details
```

Events are evidence and observability data; the aggregate state is derived/validated from allowed transitions, not arbitrary event text.

## 3. Recommended state model

```text
RECEIVED
  -> VALIDATING
  -> REJECTED | INVALID
  -> PLANNED
  -> AWAITING_APPROVAL
  -> APPROVED
  -> EXECUTING
  -> VERIFYING
  -> SUCCEEDED
       or
     FAILED
       -> ROLLING_BACK / COMPENSATING
       -> ROLLED_BACK / COMPENSATED / FAILED
```

Operations that do not require approval may transition from `PLANNED` to `APPROVED` through a policy-issued system decision in non-Production environments only where explicitly allowed.

Production state-changing operations still require the human four-eyes invariant.

## 4. Security and correctness invariants

1. **Typed operations only.** No generic shell/PowerShell/SQL command operation.
2. **Server-side identity.** Requester/approver identity is derived from authenticated platform context, not trusted from caller payload.
3. **Four-eyes Production rule.** Requester and approver are two distinct humans.
4. **Approval binding.** Approval binds to `plan_hash` (and domain payload hash where needed).
5. **Optimistic concurrency.** Mutating providers use an expected baseline/version/hash where the domain supports it.
6. **Idempotency.** Intake retries and network retries must not duplicate a successful state-changing action.
7. **Secrets by reference.** Credentials/tokens/private keys are never copied into operation/audit/AI payloads.
8. **AI separation.** AI may propose/normalize operations but cannot bypass authorization, policy or approval.
9. **Messenger Phase 1 read-only.** A WSS message cannot create/approve/execute a state-changing Production operation in the initial pilot.
10. **Evidence required.** Successful completion requires verification/evidence defined by the operation.
11. **Provider least privilege.** Execution identities are scoped to named actions/targets.
12. **No approval reuse after mutation.** Any material plan/payload change invalidates prior approval.

## 5. Relationship to current ConfigOps implementation

The current ServiceStore configuration component already proves several pieces of this model:

| Current ConfigOps type | Generic operation model |
|---|---|
| `ConfigurationChangeRequest.change_id` | `OperationRequest.operation_id` |
| `correlation_id` | `correlation_id` |
| `ActorIdentity` | authenticated actor |
| `ConfigurationChangePreview` | `OperationPlan` / preview |
| `before_hash` | target baseline/concurrency guard |
| `after_hash` | reviewed desired-payload hash |
| `ApprovalRecord.approved_after_hash` | approval-bound plan/payload hash |
| `ConfigurationAuditEvent` | `OperationEvent` / evidence |

Do not rewrite ConfigOps merely to match generic names. Introduce an adapter/application layer and migrate only when the generic model provides concrete value.

The ServiceStore runtime-config implementation currently models release-correlated and emergency changes. The Git-backed `xbank.cicd` workflow adds a separate planned `CONFIG_CHANGE` reference for source-of-truth changes outside an application release. These two configuration domains must share identity, approval and evidence concepts without being collapsed into one storage/execution mechanism.

## 6. Provider contract

A provider should expose narrow methods conceptually equivalent to:

```text
validate(request, context) -> validation_result
plan(request, context) -> immutable_plan
execute(approved_plan, context) -> provider_operation_id
status(provider_operation_id) -> provider_status
verify(provider_operation_id, context) -> verification_result
rollback(provider_operation_id, context) -> rollback_result   # when supported
```

A provider must not receive permission to perform operations outside its registered capability set.

## 7. Intake normalization

Natural-language/Jira intake produces a **candidate** operation, not an executable command.

Example:

```text
Jira summary:
"enable showAggregatedAccounts in preRelease web"

candidate:
operation_type = ToggleFeature
target = <resolved service/config target>
environment = preRelease
parameters.key = showAggregatedAccounts
parameters.value = true
```

The candidate must then be validated against catalog schemas, target catalogs, actor authorization and policy.

## 8. Suggested API boundary

Initial Control Plane API shape:

```text
POST /operations/preview
POST /operations
GET  /operations/{operationId}
GET  /operations/{operationId}/events
POST /operations/{operationId}/approve
POST /operations/{operationId}/reject
POST /operations/{operationId}/execute
POST /operations/{operationId}/rollback
```

Production policy may combine approval/execution differently at the local Production Controller boundary; the logical model remains the same.

## 9. Persistence

The domain model should be persistence-agnostic.

Minimum durable concepts:

- operation definitions/versions;
- operation requests;
- plans and hashes;
- approvals;
- execution attempts;
- append-only events/evidence;
- external references.

The current SQLite adapters are acceptable local baselines where already implemented, but the shared Control Plane should converge on the Event Store/persistence technology selected for the product rather than create one SQLite database per capability.

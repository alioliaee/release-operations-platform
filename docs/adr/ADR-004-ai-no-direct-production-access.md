# ADR-004: AI Agent Has No Direct Production Access in Phase 1

## Status

Accepted for Phase 1 project design. Organizational implementation approvals remain required where applicable.

## Date

2026-09-12

## Context

Management wants the platform to evolve toward agentic operations rather than a simple assistant. The Release & Operations Platform will therefore include an AI Agent Runtime.

Production is isolated, contains critical banking services, and already has distinct network and identity boundaries. Direct AI access to Production credentials, SSH, arbitrary shell, arbitrary SQL, or general-purpose command APIs would collapse those boundaries and make authorization/audit difficult.

The platform already has a natural safer separation: connected-zone reasoning/planning and Production-zone deterministic execution.

## Decision

The AI Agent Runtime runs in the Engineering/Management zone and has no direct network or credential access to Production in Phase 1.

The Agent interacts only through typed, allow-listed tools exposed by the Tool Gateway, for example:

- `get_release_status(releaseId)`
- `get_deployment_timeline(releaseId)`
- `get_pipeline_status(project, ref)`
- `get_config_findings(releaseId)`
- `get_release_notes(releaseId)`
- `get_jira_issue(key)`

The following capabilities are explicitly forbidden for the Agent:

- direct SSH to Production;
- direct RDP/WinRM to Production;
- arbitrary shell execution;
- arbitrary SQL execution;
- raw Production credentials;
- generic `/execute`, `/restart`, `/deploy` endpoints;
- direct Production deployment approval or execution in Phase 1.

The Agent may investigate, correlate, explain, plan and recommend. Production execution remains the responsibility of the Production Controller after human approval.

## Alternatives Considered

### Give the Agent SSH access with command restrictions in the prompt

Rejected. Prompt-level restrictions are not a security boundary.

### Let the Agent call the Deployment Agent directly

Rejected because it bypasses the Production approval/control plane and creates a powerful cross-zone action path.

### No AI integration at all

Rejected because read-only operational reasoning is useful and can be introduced safely through typed tools.

## Consequences

### Positive

- Model compromise/prompt injection does not automatically become Production command execution.
- Tool calls can be independently authorized and audited.
- AI model/runtime can evolve without changing Production trust assumptions.
- Read-only Agent value can be delivered early.

### Negative / Trade-offs

- Tool Gateway must be built and maintained.
- Some useful workflows require purpose-built tools instead of a generic shell.
- Fully autonomous Production operation is deferred.

## Security Impact

- Agent identities are scoped to Tool Gateway only.
- Tool implementations use their own service identities and least-privilege scopes.
- Sensitive Production payloads are sanitized before entering the Agent context.
- Prompt injection tests are part of Agent pilot acceptance.

## Operational Impact

Initial Agent acceptance should focus on questions such as:

- Is release X ready?
- What changed in this release?
- Which config findings require review?
- Why did the deployment fail?
- What version is currently deployed?

## Validation / Exit Criteria

- [ ] Agent host has no direct Production route.
- [ ] Agent holds no Production SSH/RDP/DB credentials.
- [ ] All tool calls are named, typed and audited.
- [ ] Prompt injection cannot obtain a forbidden capability.
- [ ] Agent can answer the agreed read-only operational scenarios.
- [ ] Production deploy remains unavailable to the Agent.

## Related Components

- `ai-agent-01`
- Tool Gateway
- `devops-control-01`
- Event Store

## Related ADRs

- ADR-002
- ADR-003

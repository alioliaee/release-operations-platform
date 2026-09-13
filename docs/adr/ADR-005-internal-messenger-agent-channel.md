# ADR-005: Use the Internal Messenger as a Read-Only AI Agent Interaction Channel

## Status

Accepted for Phase 1 project design; implementation is conditional on Bot/WSS capability discovery and Security/Messaging Platform review.

## Date

2026-09-13

## Context

The organization already uses an internal messaging system for day-to-day communication and for release-related notification/approval coordination. The system exposes a Bot capability connected through WSS.

The Release & Operations Platform already plans a bounded AI Agent in the Engineering zone that can reason over GitLab, Jira, release/config data and sanitized Production events through named typed tools. A practical interaction surface is required for the pilot.

Building a dedicated conversational UI before the Agent value is proven would add avoidable delivery cost. The existing internal Messenger may provide a familiar low-friction channel, but it must not become a shortcut around the Production isolation boundary, Tool Gateway authorization or the human deployment gate.

## Decision

Use the internal Messenger Bot as a preferred Phase 1/Phase 2 interaction channel for the AI Agent, beginning with read-only operational queries and proactive notifications.

The integration must follow this path:

```text
Internal Messenger
  -> WSS Bot Adapter
  -> AI Agent Runtime
  -> Tool Gateway
  -> named read-only tools
```

The Messenger/Bot is not a trust boundary and does not receive direct Production access or credentials.

The first pilot will not allow chat messages to directly deploy, restart, rollback, execute shell commands or execute SQL.

Messenger integration is a parallel, non-blocking workstream for the core read-only Agent pilot until the Bot/WSS protocol and identity guarantees are verified.

## Alternatives Considered

### Option 1 — Build a dedicated Agent chat UI first

**Advantages**

- full control of UX and authentication;
- no dependency on the Messenger Bot protocol.

**Disadvantages**

- higher delivery cost before Agent usefulness is proven;
- creates another UI users must adopt;
- duplicates an interaction surface already used by the organization.

### Option 2 — Use the internal Messenger Bot as the initial interaction channel

**Advantages**

- users already work in the channel;
- strong fit for release status, failure explanation and notifications;
- can reduce the amount of dedicated UI needed for the first Agent pilot;
- WSS supports an event-driven conversational adapter model.

**Disadvantages**

- depends on Bot API/WSS behavior that is not fully documented yet;
- user/channel identity guarantees must be verified;
- reconnect, duplicate and out-of-order events require deliberate handling;
- messaging UX may limit complex workflows.

### Option 3 — Keep the Agent available only through the Operations Portal

**Advantages**

- simplest security surface;
- one controlled platform UI.

**Disadvantages**

- less convenient for operational collaboration;
- weaker proactive notification experience;
- lower likelihood of daily Agent adoption.

## Consequences

### Positive

- The Agent gains a familiar interaction channel without changing the Production isolation model.
- Release/deployment information can be surfaced where the team already communicates.
- Proactive operational notifications become a first-class Agent capability.
- The dedicated Operations Portal remains focused on deterministic release/control workflows rather than needing to become a full chat product.

### Negative / Trade-offs

- A new long-lived WSS integration service/adapter must be operated.
- Messenger availability becomes a dependency for chat UX, although never for deployment correctness.
- Authorization cannot rely on natural-language identity or display names; platform identity fields must be verified.

### Risks

- spoofed/ambiguous Messenger identity;
- duplicate delivery after reconnect;
- prompt injection through chat content;
- accidental evolution from read-only chat into privileged command execution;
- sensitive information copied into messages/logs.

## Security Impact

- Bot credentials must be stored outside Git and outside Agent prompts.
- Actor/channel identity must be normalized and checked before tool access.
- Tool Gateway remains the authoritative authorization layer.
- Phase 1 Messenger tools are read-only.
- No direct Production route, SSH, SQL, service-control or deployment credential is exposed to the Bot/Agent.
- State-changing approval from Messenger requires a separate ADR and security review.

## Operational Impact

The Bot Adapter must support:

- WSS connection lifecycle;
- reconnect with bounded exponential backoff and jitter;
- heartbeat/ping-pong where required;
- idempotent message processing;
- duplicate/out-of-order event handling;
- correlation IDs and audit context;
- non-blocking notification delivery.

Messenger outage must not block release creation, deployment, health checks or rollback.

## Validation / Exit Criteria

- [ ] Bot authentication and WSS lifecycle are documented.
- [ ] Stable actor/channel/message identifiers are confirmed or an alternative safe strategy is defined.
- [ ] Read-only Agent queries work through typed tools only.
- [ ] Duplicate/reconnect tests do not cause duplicated tool effects.
- [ ] Unknown/untrusted actors are denied operational tools.
- [ ] Prompt-injection tests cannot obtain Production execution capability.
- [ ] Notification failure does not block core release/deployment workflows.
- [ ] Security/Messaging Platform implementation review is completed where required.

## Related Components

- Internal Messenger Bot Adapter
- `ai-agent-01`
- Tool Gateway on `devops-control-01`
- Event Store / Event Receiver

## Related ADRs

- ADR-004 — AI has no direct Production access
- ADR-003 — Production deployment remains human-gated
- ADR-002 — Artifact and telemetry channels remain separate

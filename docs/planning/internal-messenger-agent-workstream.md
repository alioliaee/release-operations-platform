# Internal Messenger / AI Agent Workstream

Date added to roadmap: 2026-09-13

## Position in the roadmap

This is a parallel workstream under Week 6 / AI Agent Pilot. It does not block the core read-only Agent pilot until Bot/WSS feasibility and identity guarantees are verified.

Core dependency order remains:

```text
Release/Deployment telemetry
  -> Event Store
  -> Tool Gateway
  -> AI Agent Runtime
  -> Internal Messenger interaction channel
```

The Messenger channel must not pull Agent work ahead of the Production Controller, signed release bundle, telemetry or Tool Gateway foundations.

## Planned tasks

| ID | Date | Priority | Deliverable | Dependency | Exit criterion |
|---|---|---|---|---|---|
| ROP-120 | 2026-10-19 | P0 | Bot/WSS integration discovery | ROP-089 | Auth, event schema, actor/channel identity, reconnect/heartbeat and rate limits documented without credentials |
| ROP-121 | 2026-10-20 | P1 | Read-only WSS Bot Adapter | ROP-120 | Reconnect and duplicate delivery cannot duplicate Agent actions |
| ROP-122 | 2026-10-21 | P0 | Messenger identity and authorization mapping | ROP-090, ROP-120 | Unknown identities cannot invoke operational tools; allowed reads are auditable |
| ROP-123 | 2026-10-22 | P1 | Read-only operations UX and notifications | ROP-093, ROP-121, ROP-122 | Status/timeline/failure queries and notifications work only through typed tools |
| ROP-124 | 2026-10-23 | P1 | Messenger pilot acceptance | ROP-098, ROP-123 | Group/DM/reconnect/duplicate/injection tests pass and no chat message can trigger Production execution |

## Initial use cases

- release status;
- release summary;
- deployment timeline;
- failure explanation;
- config review notification;
- release-ready notification;
- deployment success/failure/rollback notification;
- release/deployment history lookup.

## Explicit non-goals for the first pilot

- direct deploy from chat;
- direct restart from chat;
- direct rollback from chat;
- arbitrary shell or SQL;
- direct Production credentials;
- replacing the local Production human approval gate.

## Future option

Messenger-based approval may be considered only after identity, authorization, replay protection and audit guarantees are proven. It requires a separate ADR/security review and is not part of ROP-120 through ROP-124.

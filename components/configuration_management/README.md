# Configuration Management

This component is the UI-independent migration target for the legacy ServiceStore Tkinter editor and the change-control boundary for release-correlated configuration writes.

## Scope

- ServiceStore Configuration API client.
- Explicit platform/environment validation.
- No persistence of API tokens.
- JSON flattening and structural diff, including array/list paths.
- Stable exception types for auth, transport, and protocol failures.
- Release-correlated configuration change requests.
- Actor and approval metadata.
- Protected-environment policy enforcement.
- Optimistic baseline checking through canonical configuration hashes.
- Append-only audit events for validated, applied, failed, rejected and no-op changes.
- Sensitive-value redaction in audit payloads.
- Initial durable SQLite audit adapter behind an `AuditSink` abstraction.

The legacy desktop application remains a reference for operator workflow and UI behavior. New platform work should depend on this component (or its future service/API boundary), not on Tkinter.

## Write contract

Every configuration write carries:

- `change_id` and `correlation_id`;
- `release_id`;
- platform and environment;
- requesting actor identity and source;
- reason;
- optional approval metadata;
- optional expected baseline hash;
- redacted field-level old/new values;
- full before/after SHA-256 hashes.

The default policy requires a `release_id` for every write. `prod` and `production` are protected by default: approval is required and requester self-approval is rejected. These rules are configurable through `ConfigurationChangePolicy` so organizational Security/Ops policy can replace the defaults without changing orchestration code.

## Audit behavior

For a real change the service writes a `VALIDATED` event before calling the upstream ServiceStore API and an `APPLIED` event after success. An upstream failure produces `FAILED`. Stale baselines produce `REJECTED`, and identical desired/current configuration produces `NO_CHANGE` without issuing a write.

Likely secrets such as passwords, tokens, API keys, client secrets, private keys and connection strings are redacted in field-level audit values. Complete configuration snapshots are not stored in audit records; canonical hashes provide whole-document correlation without copying secrets into the event store.

## Remaining integration work

1. Expose this capability through the Operations Portal/API boundary.
2. Bind `ActorIdentity` to authenticated portal/messenger identity rather than caller-supplied values.
3. Bind approval references to the platform approval workflow/internal messenger.
4. Replace or wrap `SQLiteAuditSink` with the shared Control Plane Event Store when that persistence technology is finalized.
5. Decide whether non-release/emergency configuration changes are permitted and how they receive an auditable release/change reference.
6. Confirm the organizational four-eyes policy for Production and configure `ConfigurationChangePolicy` accordingly.

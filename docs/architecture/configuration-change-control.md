# Configuration Change Control

Status: Initial implementation baseline — 2026-09-16

## Purpose

Configuration writes are part of the release lifecycle and must not behave like anonymous direct API calls. The platform therefore treats every configuration mutation as an auditable change correlated to a release/change reference.

## Required change context

A configuration change carries:

- unique `change_id`;
- `correlation_id` for cross-component tracing;
- `release_id`;
- platform and environment;
- requesting actor identity and source;
- reason for the change;
- desired configuration;
- approval metadata where policy requires it;
- expected current/baseline hash where policy requires it.

The access token used to call the existing ServiceStore API is runtime credential material and is deliberately excluded from the domain model and audit payload.

## Default policy

The initial code policy is intentionally configurable but ships with safe defaults:

- all writes require `release_id`;
- `prod` and `production` are protected environments;
- protected-environment writes require approval;
- requester self-approval is rejected for protected environments;
- protected-environment writes require the baseline hash returned by preview;
- protected-environment approvals must be bound to the exact desired-config `after_hash` returned by preview.

These defaults are implementation safeguards, not a substitute for the organization's final Security/Ops policy. The Portal/API composition root must configure the policy explicitly once that policy is approved.

## Review and write flow

```text
Operator / Release workflow
        |
        v
Desired configuration
        |
        v
preview_change()
        |
        +--> fetch current ServiceStore configuration
        +--> canonical SHA-256 before_hash
        +--> canonical SHA-256 after_hash
        +--> redacted field-level diff
        |
        v
Review / Approval
        |
        +--> approval is bound to after_hash
        |
        v
ConfigurationChangeRequest
        |
        +--> expected_current_hash = preview.before_hash
        +--> approval.approved_after_hash = preview.after_hash
        |
        v
Policy validation
        |
        v
Re-fetch current ServiceStore configuration
        |
        +--> reject if current hash != expected_current_hash
        +--> reject if desired hash != approved_after_hash
        |
        v
Append VALIDATED audit event
        |
        v
Call ServiceStore set endpoint
        |
        +--> failure --> append FAILED --> surface failure
        |
        v
Append APPLIED audit event
```

This creates two independent integrity guards. The baseline hash prevents overwriting a configuration that changed after review, while the approval hash prevents reusing an approval for a different desired payload.

If the desired configuration is identical to current state, no upstream write is made and a `NO_CHANGE` event is appended. If current state has moved since preview, the operation is rejected with a `REJECTED` event so the operator must refresh and review the new diff.

## Audit contract

Audit events are append-only and include:

- event/change/correlation IDs;
- event type and timestamp;
- release ID;
- environment/platform;
- actor identity/source;
- approver identity, method, reference and approval timestamp when present;
- approval-bound desired configuration hash when present;
- reason;
- before/after canonical SHA-256 hashes;
- field-level added/removed/modified paths;
- redacted old/new field values;
- structured failure text when applicable.

Complete configuration snapshots are intentionally not copied into audit records. This reduces duplication and avoids turning the audit store into a secondary secret store.

## Sensitive-value handling

The initial redactor masks field paths containing common sensitive terms such as password, secret, token, API key, authorization, connection string, private key and client secret. Very large string values are truncated in audit output.

This is a defense-in-depth baseline, not a DLP system. Future Portal schemas should add explicit sensitivity metadata where configuration schemas are known.

## Persistence

`AuditSink` is the domain boundary. The initial implementation provides:

- `InMemoryAuditSink` for tests;
- `SQLiteAuditSink` as a small durable local adapter.

The accepted target architecture places the shared Event Store on the Control Plane. When that persistence technology is implemented, a new `AuditSink` adapter should be added rather than changing change-control domain logic.

## Identity and approval trust boundary

The current domain model accepts `ActorIdentity` and `ApprovalRecord` from its caller. This does not by itself prove identity or approval authenticity.

The Operations Portal/API must derive actor identity from authenticated session/service identity and approval metadata from the approved workflow (including the internal messenger integration if used). Clients must not be allowed to submit arbitrary actor/approver IDs or an arbitrary `approved_after_hash` as trusted facts. The server-side approval workflow must issue that hash from the preview that was actually reviewed.

## Open organization-policy decisions

Two policy decisions remain external to the code baseline:

1. Whether Production always requires a distinct second human approver (four-eyes), or whether specific service identities/roles may satisfy approval in defined automation cases.
2. Whether configuration changes may occur outside a release. If emergency changes are allowed, the required incident/change reference and later release reconciliation process must be defined.

Until those decisions are finalized, the implementation keeps policy configurable and defaults Production to separate requester/approver identities plus preview-bound baseline and approval hashes.

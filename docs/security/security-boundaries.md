# Security Boundaries

Status: Proposed Phase 1 security model for Architecture Freeze review.

## 1. Trust boundaries

### Boundary A — Engineering / Connected Zone

Contains GitLab, Jira integration, GitLab Runner, Control Plane, Tool Gateway, Event Store and AI Agent Runtime.

This zone may access public/internal engineering services as approved but must not receive general Production administrative access.

### Boundary B — Production / Isolated Zone

Contains Production Controller, Production FTP landing, target hosts and operational dependencies.

Production authorization and deployment execution stay inside this zone in Phase 1.

### Boundary C — Artifact Crossing

Engineering → Production through the existing two-stage FTP bridge.

Security position:

- transport does not imply trust;
- partially copied files are expected;
- every release is quarantined and cryptographically verified before use.

### Boundary D — Telemetry Crossing

Production → narrow authenticated HTTPS event route → Control Plane/Event Receiver.

Security position:

- event/status only;
- allow-listed schema;
- sanitized data;
- replay protection;
- no generic command path back into Production.

## 2. Identities

Phase 1 target identities are purpose-specific and non-personal for automation.

Required principles:

- Jenkins personal GitLab PAT is transitional and must not become the GitLab CI target credential.
- Jenkins personal Jira credential is transitional.
- shared FTP credential should be replaced for automated publishing by a dedicated release-publisher identity when possible.
- Windows personal domain account remains human-only.
- existing narrow Linux Deployment Agent service-account pattern is preferred for Production deployment automation.
- application runtime users for Oracle/Redis/RabbitMQ/Elastic are not reused automatically by the Production Controller.

## 3. AI boundary

The AI Agent is outside the Production trust zone.

Allowed:

- read GitLab/Jira/release/config/deployment context through typed tools;
- correlate and explain;
- recommend actions.

Denied:

- Production SSH;
- RDP/WinRM;
- arbitrary shell;
- arbitrary SQL;
- raw Production secrets;
- deploy/restart generic APIs;
- Production approval/execution in Phase 1.

The Tool Gateway is the authorization boundary; prompt instructions are not considered a security control.

## 4. Production Controller boundary

The Controller is deterministic infrastructure automation, not an autonomous AI runtime.

It may only execute actions defined by validated release/deployment contracts.

Required controls:

- signed release verification;
- manifest/environment/service allow-list checks;
- releaseId replay prevention;
- local human approval;
- scoped service accounts;
- fixed deployment adapters;
- structured audit log;
- deterministic rollback path;
- durable job state;
- no arbitrary remote command API.

## 5. Release signing boundary

The release private signing key remains on the Engineering/release-build side in an approved protected location.

Production receives only the public verification key.

The signing mechanism establishes artifact origin/integrity; it does not itself authorize Production execution.

Deployment requires both:

1. successful validation; and
2. local human approval.

## 6. Telemetry data policy

Outbound Production events should contain only what is required for release observability, for example:

- releaseId;
- service identifier;
- state;
- timestamp;
- correlation ID;
- version;
- sanitized error code/summary;
- health-check result.

Do not emit by default:

- passwords/tokens;
- connection strings;
- private keys/certificates;
- raw application payloads;
- PII;
- unrestricted logs;
- arbitrary SQL/query results.

## 7. Current risks accepted as transitional

The following current-state items are known and must be eliminated or contained during implementation:

- personal GitLab PAT in Jenkins automation;
- personal Jira identity in Jenkins automation;
- shared FTP account;
- personal Windows domain account used for administration;
- exact `prod-automation-01` ACLs not yet verified;
- WinRM over HTTPS not currently available on the Windows gateway;
- FTP bridge exposes partially copied files.

These are not all blockers to Architecture v1, but they are not target-state controls.

## 8. Required security review questions

Before G0 approval, reviewers should answer:

- Is the two-channel artifact/telemetry model acceptable?
- Is local human-gated Production execution acceptable for Phase 1?
- Is the proposed event route allowed behind the existing gateway, or must it use a separate backend/DNS path?
- Is mTLS required, or are signed requests with nonce/timestamp acceptable?
- Which enterprise secret store is approved?
- Can dedicated automation/diagnostics accounts be created for required systems?
- Are narrow sudo rules for Linux deployment acceptable?
- Is Windows automation required now, and if so is WinRM HTTPS permitted?

## 9. Non-negotiable Phase 1 controls

The following should be considered mandatory unless explicitly overridden by an approved ADR/security exception:

1. No AI direct Production access.
2. No arbitrary shell or arbitrary SQL tool exposed to AI.
3. No Production deployment before local human approval.
4. No deployment from an unverified FTP file.
5. No personal human credential embedded in the new Production Controller.
6. No private release signing key stored in Production.
7. No generic remote command endpoint exposed through the telemetry path.
8. Every Production state-changing action is audited.

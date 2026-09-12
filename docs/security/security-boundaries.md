# Security Boundaries

Status: Accepted as the Phase 1 project security model. Organizational approval is still required for controls owned by Network/Security/Ops.

## 1. Trust boundaries

### Boundary A — Engineering / Connected Zone

Contains GitLab, Jira integration, GitLab Runner, Control Plane, Event Receiver/Event Store, Tool Gateway and AI Agent Runtime.

This zone may access public/internal engineering services as approved but must not receive general Production administrative access.

### Boundary B — Production / Isolated Zone

Contains Production Controller, Production FTP landing, Linux deployment targets and operational dependencies.

Production authorization and deployment execution stay inside this zone in Phase 1.

The Windows Gateway remains a human-admin endpoint and is not a Phase 1 deployment target.

### Boundary C — Artifact Crossing

Engineering → Production through the existing two-stage FTP bridge.

Security position:

- transport does not imply trust;
- partially copied files are expected;
- every release is quarantined and cryptographically verified before use.

### Boundary D — Telemetry Crossing

```text
Production Controller
  → api-dev.wepod.ir narrow authenticated HTTPS route
  → Event Receiver on devops-control-01
```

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
- shared FTP credential is transitional and should be replaced for automated publishing by a dedicated release-publisher identity.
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

The release private signing key remains on the Engineering/release-build side in a protected location.

Production receives only the public verification key.

The signing mechanism establishes artifact origin/integrity; it does not itself authorize Production execution.

Deployment requires both:

1. successful validation; and
2. local human approval.

## 6. Interim secret-management policy

No enterprise Secret Manager is currently available for the project.

Until one is available, Phase 1 follows an interim containment model.

Engineering-side secrets:

- GitLab protected/masked variables or protected file variables are preferred for CI secrets.
- Runner-local secrets, when unavoidable, are stored only in OS-protected locations with least-privilege permissions.
- Personal PATs/credentials must not become target-state automation credentials.

Production-side secrets:

- remain inside Production;
- use OS-native protected credential mechanisms where available;
- otherwise use files outside the repository owned by root or the dedicated service identity with restrictive permissions such as `0600`;
- are never supplied through command-line arguments where process listings could expose them;
- are never written to logs, Release Bundles, FTP metadata, Git or AI prompts/context.

This is an interim control, not a permanent substitute for enterprise secret management.

## 7. Telemetry data policy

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

## 8. Current risks accepted as transitional

The following current-state items are known and must be eliminated or contained during implementation:

- personal GitLab PAT in Jenkins automation;
- personal Jira identity in Jenkins automation;
- shared FTP account;
- personal Windows domain account used for administration;
- exact `prod-automation-01` ACLs not yet verified;
- FTP bridge exposes partially copied files;
- no enterprise Secret Manager is currently available.

WinRM over HTTPS not being available is not a Phase 1 risk because the Windows Gateway is not a Phase 1 deployment target.

## 9. Required organizational review questions

Before organizational G0 approval, reviewers should confirm:

- the two-channel artifact/telemetry model;
- local human-gated Production execution;
- the narrow event route through `api-dev.wepod.ir` to the Event Receiver on `devops-control-01`;
- telemetry authentication choice: mTLS or signed requests with nonce/timestamp;
- acceptability of the interim secret-storage controls until an enterprise solution exists;
- creation of dedicated automation/diagnostics accounts where required;
- narrow sudo rules for Linux deployment.

## 10. Non-negotiable Phase 1 controls

The following are mandatory unless explicitly overridden by an approved security exception:

1. No AI direct Production access.
2. No arbitrary shell or arbitrary SQL tool exposed to AI.
3. No Production deployment before local human approval.
4. No deployment from an unverified FTP file.
5. No personal human credential embedded in the new Production Controller.
6. No private release signing key stored in Production.
7. No generic remote command endpoint exposed through the telemetry path.
8. Every Production state-changing action is audited.
9. Phase 1 deployment automation targets Linux only.
10. Secrets never enter source control, release bundles, telemetry payloads or AI context.

# G0 Architecture Review Checklist

This checklist distinguishes **project architecture decisions already frozen** from **organizational approvals and implementation verification still pending**.

## A. Project architecture decisions

- [x] ADR-001: GitLab CI is the target release-creation pipeline.
- [x] ADR-002: Artifact and telemetry channels remain separate.
- [x] ADR-003: Production deployment remains locally human-gated in Phase 1.
- [x] ADR-004: AI Agent has no direct Production access in Phase 1.
- [x] Phase 1 deployment targets are Linux only; Windows Gateway automation is out of scope.
- [x] Event Receiver placement is `devops-control-01` behind a narrow `api-dev.wepod.ir` forwarding route.
- [x] No enterprise Secret Manager is currently available; interim minimum-exposure secret handling is part of Phase 1 design.

## B. Network

- [x] Internal `api-dev.wepod.ir` split-DNS behavior observed.
- [x] Production-zone Linux → internal gateway HTTPS connectivity observed.
- [x] Redis / RabbitMQ / Elastic / Oracle TCP paths observed from tested Linux host.
- [x] Windows Gateway RDP reachable from tested Linux host.
- [x] Windows Gateway WinRM HTTPS is currently not listening (`5986` refused); not a Phase 1 blocker.
- [ ] Candidate `prod-automation-01` connectivity tested on the actual VM.
- [x] Production FTP landing confirmed: `titan.fanapsoft.com:/FileTransfer/deploy`.
- [ ] FTP active/passive mode documented for implementation/firewall work.
- [ ] Network/API Gateway approval obtained for the narrow Event Receiver forwarding route.

## C. Artifact boundary

- [x] Two-stage FTP bridge documented.
- [x] Partial Production-side file visibility documented.
- [x] File existence explicitly rejected as a readiness signal.
- [ ] Readiness descriptor/schema finalized during Release Pipeline implementation.
- [ ] Signed Release Bundle schema finalized.
- [ ] Public verification key distribution procedure finalized.
- [ ] Replay/environment/service validation rules implemented and tested.

## D. Identity and access

- [x] Existing narrow Linux Agent service-account sudo model documented and selected as the deployment-identity pattern.
- [x] Shared FTP account identified as transitional risk.
- [x] Personal GitLab PAT in Jenkins identified as transitional risk.
- [x] Personal Jira credential in Jenkins identified as transitional risk.
- [x] Personal Windows domain account marked human-only.
- [x] Application runtime identities will not be reused automatically for Operations/Controller access.
- [ ] GitLab CI non-personal target identity selected/created.
- [ ] Dedicated FTP publisher identity approved/created.
- [ ] Jira reader/writer automation identities approved/created as required.
- [ ] Production Controller local service identity approved/created.
- [ ] Linux deployer identity and narrow sudo policy approved/created.
- [ ] Diagnostics identities for Oracle/Redis/RabbitMQ/Elastic approved where required.
- [ ] Interim secret-storage controls reviewed/accepted by Security.
- [ ] Enterprise Secret Manager adoption tracked as a later hardening item.

## E. Production execution

- [x] Production Controller logical placement accepted: existing unused Linux VM in the Production zone is the candidate host.
- [x] Local human approval workflow accepted for Phase 1.
- [x] Asynchronous durable deployment job/state model accepted.
- [x] Health check and deterministic rollback are required parts of the design.
- [x] Windows Gateway excluded as a Phase 1 deployment target.
- [ ] Actual `prod-automation-01` host resource/connectivity baseline verified.
- [ ] Single-production-deployment lock behavior finalized and tested.

## F. Telemetry

- [x] Event Receiver logical placement selected: `devops-control-01`.
- [x] `api-dev.wepod.ir` is transport/forwarding only for the narrow event route.
- [x] Retry/offline queue behavior required so telemetry outage does not block deployment.
- [x] Outbound data is allow-listed/sanitized.
- [x] No inbound generic command route is allowed.
- [ ] Event schema finalized.
- [ ] Network/API Gateway route approved and configured.
- [ ] Authentication method selected with Security: mTLS or signed request with timestamp/nonce/replay protection.

## G. AI boundary

- [x] Agent host remains outside Production network boundary.
- [x] Tool Gateway is the only Agent action/data interface.
- [x] Direct SSH/RDP/WinRM/SQL/shell access is explicitly denied.
- [x] Phase 1 Agent remains read-only/investigative.
- [x] Production deploy/approval is unavailable to the Agent.

## H. Project Freeze vs Organizational G0

**Project Architecture Freeze v1:** complete on 2026-09-12.

Do not mark organizational `G0 Architecture Approved` until:

1. Network, Security and Operations review the controls they own;
2. no unresolved P0 Network/Security/Ops issue remains;
3. open `VERIFY` items are assigned/accepted as non-blocking;
4. required infrastructure, firewall/API Gateway and service-account requests are ready or submitted.

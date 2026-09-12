# G0 Architecture Review Checklist

Use this checklist for the Network / Security / Operations architecture review.

## A. Architecture decisions

- [ ] ADR-001: GitLab CI is accepted as the target release-creation pipeline.
- [ ] ADR-002: Artifact and telemetry channels remain separate.
- [ ] ADR-003: Production deployment remains locally human-gated in Phase 1.
- [ ] ADR-004: AI Agent has no direct Production access in Phase 1.

## B. Network

- [x] Internal `api-dev.wepod.ir` split-DNS behavior observed.
- [x] Production-zone Linux → internal gateway HTTPS connectivity observed.
- [x] Redis / RabbitMQ / Elastic / Oracle TCP paths observed from tested Linux host.
- [x] Windows Gateway RDP reachable from tested Linux host.
- [x] Windows Gateway WinRM HTTPS is currently not listening (`5986` refused).
- [ ] Candidate `prod-automation-01` connectivity tested on the actual VM.
- [ ] Exact Production FTP landing hostname/path confirmed.
- [ ] FTP active/passive mode documented for implementation/firewall work.
- [ ] Event Receiver backend/route approved.

## C. Artifact boundary

- [x] Two-stage FTP bridge documented.
- [x] Partial Production-side file visibility documented.
- [ ] Readiness descriptor/schema approved.
- [ ] Signed Release Bundle contract approved.
- [ ] Public verification key distribution approach approved.
- [ ] Replay/environment/service validation rules approved.

## D. Identity and access

- [x] Existing narrow Linux Agent service-account sudo model documented.
- [x] Shared FTP account identified as transitional risk.
- [x] Personal GitLab PAT in Jenkins identified as transitional risk.
- [x] Personal Jira credential in Jenkins identified as transitional risk.
- [x] Personal Windows domain account marked human-only.
- [ ] GitLab CI target identity selected.
- [ ] Dedicated FTP publisher identity approved/created.
- [ ] Jira reader/writer target identities approved.
- [ ] Production Controller local service identity approved.
- [ ] Linux deployer identity/sudo policy approved.
- [ ] Diagnostics identities for Oracle/Redis/RabbitMQ/Elastic approved where required.
- [ ] Enterprise secret store selected.

## E. Production execution

- [ ] Production Controller placement approved.
- [ ] Local approval UI/workflow accepted.
- [ ] Deployment job state model accepted.
- [ ] Health-check strategy accepted.
- [ ] Rollback model accepted.
- [ ] Single-production-deployment lock requirement accepted.

## F. Telemetry

- [ ] Event schema approved.
- [ ] Event route approved.
- [ ] Authentication method selected: mTLS or signed request.
- [ ] Retry/offline queue behavior accepted.
- [ ] Outbound data allow-list accepted.
- [ ] No inbound generic command route confirmed.

## G. AI boundary

- [ ] Agent host remains outside Production network boundary.
- [ ] Tool Gateway is accepted as the only Agent action/data interface.
- [ ] Direct SSH/RDP/WinRM/SQL/shell access is explicitly denied.
- [ ] Phase 1 Agent remains read-only/investigative.

## G0 exit rule

Mark `G0 Architecture Approved` only when:

1. all four ADRs are accepted or explicitly revised;
2. no unresolved P0 Network/Security/Ops issue remains;
3. open `VERIFY` items are either assigned owners/dates or accepted as non-blocking;
4. required infrastructure, firewall and service-account requests are ready to submit.

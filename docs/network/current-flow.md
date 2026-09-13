# Current Network & Transfer Flow

Status: Verified/observed baseline updated on 2026-09-13.

This document records current behavior only. Unknown details remain explicitly marked instead of being inferred.

## 1. Internal `api-dev.wepod.ir` resolution

Observed from a Production-zone Linux host:

```text
DNS server: 10.20.17.16
api-dev.wepod.ir → 10.20.19.49
```

Observed from the Windows system hosting/serving the internal api-dev path:

```text
DNS server: 10.20.18.35
api-dev.wepod.ir → 10.20.19.49
```

The DNS servers differ, but both return the same internal endpoint.

Conclusion:

- Internal DNS/split-horizon behavior is present.
- Production traffic to `api-dev.wepod.ir` does not need to traverse the public CDN path.

## 2. Verified Production-zone route

Observed from Linux host `10.20.19.81`:

```text
ip route get 10.20.19.49
→ 10.20.19.49 dev ens192 src 10.20.19.81
```

Conclusion:

- `10.20.19.49` is reached directly over the connected network from this host.
- No default-gateway hop is required for this source/destination pair.

## 3. Verified HTTPS path

Observed from the same Linux host:

```text
https://api-dev.wepod.ir/
→ 10.20.19.49:443
→ TLS succeeds
→ HTTP/2
→ Microsoft-IIS/10.0
→ HTTP 404 for `/`
```

The 404 is not a connectivity failure. It confirms that the request reached the HTTP server but the root route is not defined.

Verified layers:

```text
DNS      OK
Route    OK
TCP/443  OK
TLS      OK
HTTP     OK
Root URI 404 / not configured
```

## 4. External vs internal path

Known external-facing logical path:

```text
External client
    ↓
CDN
    ↓
api-dev
    ↓
Gateway
    ↓
Production service/host
```

Verified internal Production path:

```text
Production host
    ↓
Internal DNS
    ↓
api-dev.wepod.ir = 10.20.19.49
    ↓
IIS / Gateway
    ↓
Internal service route
```

Do not assume the public CDN is in the path for Production-originated internal calls.

## 5. FTP transfer topology

Current transfer is a two-stage asynchronous bridge:

```text
Jenkins / future GitLab Release Runner
          │
          ▼
Non-Production FTP endpoint
          │
          │ transfer job (interval/trigger unknown)
          │ observed delay: at least 1–2 minutes
          ▼
Production FTP endpoint
  titan.fanapsoft.com
          │
          ▼
Production landing directory
  /FileTransfer/deploy
```

Verified Production FTP details:

- Hostname: `titan.fanapsoft.com`
- Observed address from Production-zone Linux: `10.60.162.25`
- FTP port: `21`
- Production landing path for release ZIP files: `/FileTransfer/deploy`
- Current FTP credential is shared between automation and human operator use; secret values are intentionally not recorded.

Observed transfer behavior:

- Non-Production and Production use distinct FTP endpoints/servers.
- A background job transfers files from Non-Production to Production.
- Transfer is not real-time.
- Any uploaded file may be transferred.
- Files may appear on the Production side before fully copied.
- File size can grow over time until transfer completes.
- Rename is available on the Non-Production side.
- FTP Active/Passive mode is unknown.

## 6. Critical design constraint: partial files are visible

The existing transfer layer does not provide atomic delivery semantics.

Therefore this is unsafe:

```text
if file exists:
    import_release()
```

The Production Controller must never interpret existence as completion.

### Required Production Controller intake rule

A release may move from `RECEIVED` to validation only after all of the following are true:

1. A release readiness descriptor exists.
2. The expected artifact filename matches.
3. The observed file size equals the expected size.
4. The observed file size is stable across multiple polls.
5. SHA-256 of the completed file matches the expected SHA-256.
6. Release signature/checksum/manifest validation succeeds.

Only then may the release become `READY`.

### Recommended readiness descriptor

Example:

```json
{
  "releaseId": "REL-2026-0912-001",
  "artifact": "xbank-3.15.0.zip",
  "size": 104857600,
  "sha256": "<expected-sha256>",
  "createdAt": "2026-09-12T00:00:00Z"
}
```

The descriptor is metadata only; it does not replace the signed release manifest.

### Why source-side rename alone is insufficient

A `.part → .zip` rename on the Non-Production FTP side is useful, but cannot be trusted as the only completion signal because:

- the transfer job copies all files;
- transfer scheduling/order is not known;
- the Production-side file itself is observed growing over time;
- the marker/renamed file could arrive before the large artifact has completely finished copying.

Therefore Production must independently verify file stability, expected size and cryptographic hash.

## 7. Verified service connectivity from the current Production-zone Linux host

The following TCP probes were run from the currently accessible Production-zone Linux/Beta host. These results verify network reachability from that host only. The future `prod-automation-01` candidate is expected to have similar placement, but per-host ACL/firewall behavior remains `VERIFY` until tested directly.

| Destination / Role | Port | Result | Interpretation |
|---|---:|---|---|
| Linux host `10.20.19.81` | 22 | OPEN | SSH is listening on this address. If this is the source host itself, this proves the local SSH service, not cross-host reachability. |
| Windows/API gateway `10.20.19.49` | 5986 | REFUSED | WinRM over HTTPS is not currently listening/available on this endpoint. This is a service/configuration issue rather than a routing timeout. |
| Windows/API gateway `10.20.19.49` | 3389 | OPEN | RDP is reachable from the tested Linux host. Human access remains preferred through VDI; RDP is not the target automation interface. |
| Oracle endpoint `10.18.100.2` | 1525 | OPEN | Oracle listener/network path is reachable on the observed non-default port 1525. |
| Redis endpoint `10.20.19.72` | 6379 | OPEN | Redis TCP path is reachable. |
| Redis/Rabbit endpoint `10.20.19.73` | 6379 | OPEN | Redis TCP path is reachable. |
| RabbitMQ management endpoint `10.20.19.73` | 15672 | OPEN | RabbitMQ management/API path is reachable. |
| RabbitMQ AMQP endpoint `10.20.19.73` | 5672 | OPEN | AMQP TCP path is reachable. |
| Elastic endpoint `dbelcfpsbpp0501.fst` → `10.20.39.108` | 9200 | OPEN | Elasticsearch HTTP/API port is reachable. A forward/reverse DNS mismatch warning was observed and should be treated as a DNS hygiene item, not a failed network path. |
| Production FTP `titan.fanapsoft.com` → `10.60.162.25` | 21 | OPEN | Confirmed Production FTP host. Release ZIPs land under `/FileTransfer/deploy`. |
| `10.20.17.16` | 21 | REFUSED | Port 21 is not listening there. This address is already known as a DNS resolver and is not the Production FTP endpoint. |

### Important consequences

- The future Production Controller has a strong chance of reaching the required operational services if its actual ACLs match the Beta host, but this remains an assumption until tested on that exact VM.
- WinRM/HTTPS on the Windows gateway is currently not usable because port 5986 is refused. Windows deployment is out of Phase 1 scope, so this is not a Phase 1 blocker.
- Oracle uses port `1525` in the observed environment; do not assume the default `1521` in firewall or implementation requests.
- Redis, RabbitMQ and Elastic are reachable from the tested Production-zone host. Phase 1 access should remain diagnostics/read-only wherever possible.
- The Production Controller artifact intake should target `titan.fanapsoft.com:/FileTransfer/deploy`, subject to its own dedicated read/import identity and final FTP mode details.

## 8. Open verification items

The following details are still unknown and should remain `VERIFY`, not assumptions:

- Transfer job exact schedule/trigger mechanism.
- FTP Active vs Passive mode.
- Transfer-job account and service ownership.
- Whether source rename is mirrored as rename or implemented as a new copy.
- Exact external reverse-proxy path after CDN.
- Network/Security/API Gateway implementation of the selected Event Receiver forwarding route.
- Authentication design for future Production telemetry events.
- Exact per-host ACL/firewall reachability from the candidate `prod-automation-01` once access is restored.

## 9. Architecture impact

Current findings support the following Phase 1 design:

```text
Artifact channel:
GitLab Release Runner
  → Non-Prod FTP
  → asynchronous transfer job
  → titan.fanapsoft.com:/FileTransfer/deploy
  → Production Controller quarantine/validation

Telemetry channel:
Production Controller
  → internal api-dev.wepod.ir path
  → narrow authenticated event route
  → Event Receiver on devops-control-01
```

The artifact and telemetry channels remain logically independent.

## 10. ROP-006 status

`ROP-006 — Document current FTP topology, account scope and directory layout`: **COMPLETE.**

The exact transfer schedule, FTP mode and transfer-job ownership remain implementation verification items; they do not prevent the current-state FTP baseline from being complete.
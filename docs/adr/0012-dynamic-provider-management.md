---
title: Dynamic provider management
description: Workspace-registered endpoints as the destination authority, without deployment allowlists.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-28
---

# ADR 0012: Dynamic provider management

Accepted on 2026-11-28.

Workspace AI Management is the sole provider-configuration interface. A
current Platform Admin registers a hosted or local base URL, registers and
probes a model, binds its slot and approves processing policy without
editing environment settings or redeploying. The provider registry is the
destination authority: endpoint and execution are immutable for a
provider, so replacing a destination means a new provider, a new model
revision and a new applicable policy decision.

Registration validates an absolute HTTP(S) URL and any canonical literal
address. Hosted endpoints require HTTPS and a globally routable literal
address; local endpoints allow HTTP or HTTPS and a private or loopback
literal address. Non-canonical numeric host forms are caught by the
resolved-address check at dispatch. Metadata service hostnames and IP
addresses, userinfo, queries, fragments, encoded or path traversal
ambiguity, invalid ports, whitespace and a trailing slash are rejected. A
syntactically valid hostname may be registered while its DNS or service is
unavailable; its actual resolution is validated before every dispatch.

Dispatch keeps the existing transport guards. Every resolved address must
match the execution class: hosted requires globally routable unicast;
local requires the private and loopback ranges. IPv4-mapped IPv6 addresses
are normalized before classification. Mixed answers, empty resolution,
metadata, link-local, unspecified, multicast, reserved and broadcast
destinations are rejected before egress. The gateway pins the validated
address, keeps the original host identity for TLS, allows only POST to the
configured origin and path, and rejects redirects and ambient proxies.

`AI_HOSTED_MODEL_ENDPOINTS` and `AI_LOCAL_MODEL_ENDPOINTS` are removed
without an alias or replacement allowlist. Values left in an older
installation have no effect. The model master key, credential encryption
and data-class processing policy stay separate from destination selection:
registration authorizes choosing a destination, not sending QUERY,
PERSONAL or APPLICATION data. [ADR 0014](0014-global-model-processing-policy.md)
replaces the per-revision, per-purpose processing approval with two
installation-wide hosted knowledge switches; binding a hosted model remains
the destination decision, and a disabled knowledge class still blocks that
source. The synthetic probe remains admin-only and contains no tenant
material.

A trusted Platform Admin can direct traffic to an internal endpoint that is
not a model service. Application-level syntax and address validation cannot
distinguish the two, so this is not full SSRF isolation. This
endpoint-approval change partially supersedes the installation endpoint
allowlist in [ADR 0011](0011-python-intelligence-runtime.md). ADR 0011's
runtime topology, credential encryption, exact revision approvals and
operation ledger still apply; its document, secrets and transport clauses
are unchanged. Production deployments should segment networks and restrict
egress as infrastructure controls. This decision adds no configuration
feature for that.

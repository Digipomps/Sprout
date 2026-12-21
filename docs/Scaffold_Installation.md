# Purpose-driven scaffold installation

## Guided Linux setup (candidate, 2026-12-17)

On an interactive Linux terminal, bare `sprout` offers server setup, status
or personal onboarding. Piped input retains the existing onboarding contract.
`sprout server` opens setup directly. It requires no personal account, local
model, GPU or graphical desktop. Choose a purpose from the signed list, enter
the server's own DNS name and review all three images before accepting.

The default publisher domain is `haven.digipomps.org`. Without a separately
verified publisher key, discovery and explicit first-contact trust still
apply. The default endpoint must be operational before using this path.
Giving `server` an independently verified `--trusted-publisher-key` selects
the signed HTTPS catalog at `/v1/software/catalog` on the selected domain
before lookup. This grants no identity rights. There is no retry through
another trust source, domain or environment after a verification failure.
A signed local catalog also works. For network-free installation supply
both `--offline` and `--catalog` with preloaded images.

For a prepared host, preview the plan with `sprout server plan --host haven.example.org`.
Use the same options without `plan` for installation. Sprout suggests
`https://haven.example.org` and `https://admin.haven.example.org` with local
ports 9089 and 9098. Override the latter origin with `--admin-public-origin`.
DNS, HTTPS routing including Admin from the node, registry access, Linux
administrator access, Docker, Python 3, OpenSSL, util-linux and libjemalloc2
are host prerequisites. DNS, the HTTPS proxy and credentials for
private registries must already be configured.

On Debian 12 or 13 with APT, interactive server setup offers missing
prerequisites in the same plan. The root administrator must type
`installer` on a terminal after reading the package and service list.
Any other response cancels this plan. Plan-only and offline operation
never install packages. Piped input and `--yes` cannot authorize APT.
The allowed packages are python3, openssl, util-linux, libjemalloc2,
docker.io and, on Debian 13, docker-cli. The host's configured repositories
and dependencies apply. Installing Docker can start its daemon and change
network rules. No package removals are permitted. After APT, Sprout checks
the host and revalidates the signed catalog before applying the service plan.
Package changes persist if a later phase fails. A stopped daemon must be
restored by the operator. No automatic privilege escalation is performed.

Repeat the same options after interruption. A cached image is reused only
after repository, digest and architecture match. `sprout server status`
checks the default running service without contacting the publisher.
Use `--instance NAME` consistently for a nondefault installation.

For isolated acceptance, `Scripts/test_server_linux.py --help` lists inputs.
The fresh phase requires a terminal and refuses a populated image store
or existing service root. The administrator confirms the installation.
It verifies the operator-supplied binary digest, preview, refusal, install,
real status, public web build and repeat. After a separate authorized reboot,
the verify-reboot phase compares the original owner, Admin fingerprint,
manifest, generation and images. It never reboots or removes services.
Keep the evidence directory private. The harness automates inputs and cannot
measure a first-time user's effort or prove personal sign-in.

On 2026-12-17, the HD-0704 candidate passed fresh installation, repeat and
host reboot on an isolated Debian 13 x86_64 VM. The test used the three
HAVEN executables from revision 5648e37c63dc92ea9ccd8b75fbd82a1d6958b47f
with a private catalog, pinned test publisher, DNS, TLS proxy and registry.
The node image included a trust bundle for the lab CA. Public distribution,
default publisher discovery, sign-in and other OS versions require separate
verification. Package installation requires the server administrator's own
terminal. Piping the confirmation text into Sprout fails.

## Public distribution check for Digipomps

Use Python 3.10+ and OpenSSL 3. This is a release operator check. The Linux
server does not need it. It reads only fixed HTTPS hosts without Docker login
or redirects. A diagnostic run without an independent decision returns a
nonzero status even if public endpoints are reachable.

```sh
python3 -B Scripts/check_public_stack.py staging
python3 -B Scripts/check_public_stack.py prod
```

Use the exact bytes of the reviewed CellScaffold CI receipt
(`haven.release.image-set.v1`, containing webImage, adminImage and nodeToolsImage).
The separate operator decision is a JSON object with these required fields.

| Field | Meaning |
| --- | --- |
| approved | Boolean true only after approval for this environment |
| domain | Exact environment host |
| publisher | Independently confirmed Ed25519 public key in unpadded base64url |
| commit | Reviewed 40-character CellScaffold revision |
| workflow_run_id | Corresponding CI run ID |
| image_set_sha256 | Hex SHA-256 of the complete reviewed receipt |
| version | Shared release version for all three images |

Keep the decision in the trusted deployment channel. It is an operator input.
The checker cannot authenticate its author or independently confirm CI provenance.
Never derive approval from the endpoint being tested. Review image contents
and publication rights before granting anonymous access. Do not expose the
history of a private repository to make one image public.

```sh
python3 -B Scripts/check_public_stack.py staging --approved "$DECISION" --image-set "$RECEIPT" --prepare
python3 -B Scripts/check_public_stack.py staging --approved "$DECISION" --image-set "$RECEIPT"
```

Preparation checks current domain trust and the three approved manifests,
then emits a JSON environment proposal. It never writes server configuration.
Review existing overrides, especially SPROUT_EXECUTABLE_CATALOG_PATH, which
takes precedence over runtime signing. Preserve prior deployment settings for
rollback. Apply through the deployment owner only. The second command also
requires a live signed catalog matching the decision. Repeat for prod with its
own owner and approval after staging acceptance.

The check targets the current three-role Digipomps GHCR profile and its
restricted canonical JSON fields. It fails closed on unsupported metadata.
Manifest access alone cannot confirm layer downloads, native architecture,
successful startup or owner access. Follow with the real Linux acceptance
above on an empty host, including a separate first-contact preview without
a command-line publisher key. Repeat on new releases and trust changes.

## Scaffold administration

`sprout scaffold` is the lightweight CLI entry point for a scaffold administrator.
`sprout onboard --role scaffoldadmin` enters the same flow. Existing personal
Entity onboarding remains available through `sprout onboard`; local software
installation does not grant remote Entity, Agreement or bridge privileges.

## User flow

1. Select a HAVEN domain. Fetch and verify its public trust descriptor.
2. Confirm its publisher key once, or provide an independently verified pin with
   `--trusted-publisher-key`. `--yes` never creates implicit first-contact trust.
3. Fetch the signed executable catalog. It declares which exact purpose IDs
   each scaffold supports, its dependencies, version, channel and platform.
4. Choose one or more purposes from the menu, or pass `--purpose ID,ID`.
   The CLI shows all selected scaffolds and dependencies before applying.
5. Sprout asks Docker to download immutable OCI image references, verifies each
   resulting RepoDigest, and atomically records the complete installation.
6. On Linux, normal installation requires an explicit signed three-role stack:
   `cellscaffold-web-stack-v1` → `cellscaffold-admin-v1` → `cellscaffold-node-agent-v1`.
   It enrolls separate web and Admin owners through strict offline ceremonies,
   creates a fresh paired channel credential and node signing key, then starts
   the isolated dependencies. Admin must accept a real fresh signed snapshot
   before web canonical provisioning proceeds. Web readiness, exact build,
   login/access boundary, selected-purpose discovery and restart must succeed
   before the aggregate service receipt says `ready`.
7. `sprout scaffold status --instance NAME` measures the actual service;
   plain `status` checks the images referenced by the image receipts.

```sh
sprout scaffold --domain staging.haven.digipomps.org
sprout scaffold purposes --domain staging.haven.digipomps.org
sprout scaffold plan --domain example.org --purpose purpose://scaffold.operations
sudo sprout scaffold install --domain example.org --purpose purpose://scaffold.operations \
  --instance scaffold --port 9089 --public-origin https://scaffold.example.org \
  --admin-port 9098 --admin-public-origin https://admin.example.org
sudo sprout scaffold status --instance scaffold
# Explicitly download images without creating an owner or starting a service:
sprout scaffold install --domain example.org --purpose purpose://scaffold.operations --download-only
sprout scaffold status
```

The domain must actually publish a v1.1 catalog. A 404, unsigned catalog, expired
catalog or missing purpose is an error, never an implicit fallback to arbitrary
software. A local signed catalog is supported with `--catalog FILE`; its initial
publisher key must be supplied explicitly. `--root` chooses catalog trust and
image-receipt state. Service state always lives below `/var/lib/haven-sprout/NAME`;
it cannot be redirected to an arbitrary host path. The shared `/var/lib/haven`
parent is never created or changed. Existing system ancestors must allow UID995
read/traversal before any pull; Sprout creates only its dedicated root and instance.

An existing `/var/lib/haven/sprout/NAME` from v0.3.0 stops all service operations
with `legacy_instance_requires_explicit_recovery`, including partial state and
symlinks. Keep that generation and its keys for explicit operator recovery;
there is no automatic migration, adoption, or replacement owner. Do not run
old and new installers concurrently for the same instance.

## What the signature proves

Catalog version `1.1` adds optional artifact fields `purpose_ids`, `dependencies`
and `installation`. Installation requires these fields and rejects legacy
metadata-only entries. `installation` currently supports `oci-image` with
`image` (registry/repository@sha256:digest), `container_platform`, and optional
`service_profile`. Activation requires exactly one web-stack, one Admin and one
node-agent role, with the exact dependency chain above and no extra artifacts.
All roles require the same trusted publisher and compatible platform. Only the
web role declares the selected purposes. Legacy `cellscaffold-web-v1` metadata
remains readable for download and recovery checks, but cannot start a new
production service by itself. Unknown roles cannot execute service setup.
`sha256_b64url` must encode that same OCI manifest digest; `download_url` must
name its registry manifest URL. Docker performs the OCI download and content
integrity verification. The catalog's pinned Ed25519 publisher authorizes that
exact digest with signing type `catalog-ed25519`, identity equal to `issued_by`.
This is not a claim that optional cosign/SBOM/provenance evidence was verified.

Purpose matching is exact, publisher-declared matching, not semantic inference
from free text. Unknown purposes, multiple matching artifacts for a purpose,
wrong platform/channel, missing dependencies and dependency cycles fail before
any pull. One artifact can cover multiple purposes. Dependencies are installed
once in dependency order. A failure leaves already downloaded image layers in
Docker's cache but publishes no new partial installation receipt. Reapplying is
safe and Docker reuses already verified layers.

## Runtime boundary

Normal installation requires Linux, root, Python 3 at `/usr/bin/python3`, Docker
Engine on the local Unix socket, `unshare`, `setpriv`, OpenSSL with Ed25519 support, `libjemalloc.so.2`, and
registry read access. Missing prerequisites stop before image download. Sprout
does not install these host packages or configure DNS, firewalls or a TLS proxy.
`--public-origin` must be an HTTPS DNS origin, optionally with a nondefault port (omit explicit `:443`). The
web container binds only `127.0.0.1:PORT`; Admin uses the separately supplied
`--admin-port` and `--admin-public-origin`. Both require preconfigured TLS proxies.
Admin HTTPS must actually work for signed node ingestion; the installer verifies
its TLS readiness/build. Public web TLS remains a separate acceptance check
(`public_tls_verified: false` at the top level). Keep Admin's `/health/restore-audit`
and `/metrics` off the public proxy; the installer uses the private bearer only
on loopback. Local channel installation grants no human Admin role.

Visible fixed limits are web 2 GiB/2 CPU/512 PIDs, Admin 1 GiB/1 CPU/256 PIDs and
node 256 MiB/0.25 CPU/64 PIDs, with bounded logs. Admin/node have read-only root
filesystems, private writable volumes, all capabilities dropped and no Docker
socket. The node reports its own sidecar observations, not host fleet metrics.
Its strict persistent sequence mode rejects a missing/corrupt counter and any
sequence override; it never resets the counter or rotates the signing key.

The coordinator is embedded in the CLI executable. It accepts no shell fragments,
arbitrary environment or mounts from the catalog. It runs the image's exact
bootstrap binary offline as UID 995, creates fresh local vault keys, verifies the
owner/build-bound manifest, and provisions missing canonical runtime identities
before ordinary production startup. It uses no existing staging vault or
production bypass. The accepted container has `unless-stopped` restart policy.
This assumes Docker itself is configured to start at boot on the host.
The selected purposes configure discovery policy, and each is queried before
acceptance. Discovery grants no Entity/capability access; authenticated end-user
operations and descriptor-signature verification are separate checks.

A failed installation keeps its private generation and keys for diagnosis or
retry. A renewed signed catalog may have a different payload hash. Repetition
requires the same publisher, catalog domain/ID and every operative field (all
image pins, origins, ports, purposes, profile and limits); only that evidence hash
may differ. The original request/hash and container labels remain unchanged.
`catalog-verification.json` records the latest verified evidence separately; the
receipt distinguishes current `catalog_sha256_b64url` from
`initial_catalog_sha256_b64url`. Status does not fetch/renew catalog evidence:
it reports the initial catalog binding loaded from state, while the latest
install-verified hash remains in `catalog-verification.json`.
Repeating the same request reuses that generation; a changed image or
configuration for an existing instance is rejected. This is a fresh-install
profile with one narrowly defined recovery transition: a v0.3.1 web request
at phase `enrolled` may add the explicit dependency stack while preserving its
exact image/build, instance/root, origin/port, purposes, owner, generation,
enrollment and manifest. A private `stack-upgrade.json` records old/new request
hashes, the exact stopped provision container and preserved file hashes before
side effects. The old failed container and environment are archived, not deleted.
Unknown, ready, canonical-ready or changed web requests are refused. Legacy state
did not store its publisher pin: the new journal records fresh verified catalog
authority and explicitly does not claim historical signer continuity.

Admin state lives in its own `admin-data` volume, with separate `admin-secrets`,
`node-secrets` and `node-state`. The web receives only the paired client credential.
An interrupted Admin ceremony may retry only `verify-owner` against the same
image/journal; a missing fingerprint checkpoint remains an unknown outcome and
requires operator recovery. It cannot silently reenroll or heal keys. Repeating
the same accepted request restarts all three exact owned containers as needed;
status is read-only and rejects disabled restart policies on any member. A failed
Admin verifier can reuse its exact container, but the receipt is read only from
that invocation's nanosecond StartedAt boundary and the stopped run is checked
before and after capture. Process exit time is not a log cutoff: Docker may
timestamp the final stdout line later. Earlier failure output cannot poison a
later receipt.
Receipt fields include the public owner pins, exact images,
request/catalog binding and observed node counter. An observed counter is not a
claim that that precise value was accepted remotely; Admin independently verifies
fresh signature-bound telemetry. Ongoing freshness requires the node sidecar's
60-second loop. No mutable image or general in-place upgrade path is introduced.

`--download-only` preserves image-only installation and its `installed-not-started`
receipts. It also permits macOS use with a compatible Docker engine and catalog
platform entries. Automatic service activation currently targets Linux. Sprout
identity commands and planning do not require Docker. No native Mac/Linux
CellScaffold bundles are published by the inspected release workflow.

The CellScaffold server's typed catalog must preserve the new fields when it
serves a pre-signed catalog; dropping them invalidates the signature. The
companion server change adds that support and optional OCI environment wiring.

`install --offline` verifies only images already present in Docker and writes the
same signed-source receipts. It fails if any digest is missing, never contacts
the registry, and explicitly reports that no download occurred. This supports
air-gapped/preloaded hosts; it is not evidence that a fresh registry pull works.

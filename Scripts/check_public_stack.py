#!/usr/bin/env python3
"""Read-only deployment checks for Digipomps' three-image Linux server profile.

No Docker session, private credentials, redirects, automatic trust or writes.
Requires Python 3.10+ and OpenSSL 3. Not a general catalog validator.
"""
import argparse
import base64
import datetime as dt
import hashlib
import http.client
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit, urlencode

DOMAINS = {"prod": "haven.digipomps.org", "staging": "staging.haven.digipomps.org"}
ROOT = "/.well-known/haven-scaffold-admin-trust-root.json"
CATALOG = "/v1/software/catalog"
PURPOSE = "purpose://operate-local-haven-agent"
ROLES = ("web-stack", "admin", "node-agent")
REPOS = ("cellscaffold-web", "cellscaffold-admin", "cellscaffold-node-admin-tools")
LIMIT = 1048576


def require(ok, code):
    if not ok:
        raise ValueError(code)


def unique(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj), "duplicate_key")
    return obj


def parse(raw):
    require(len(raw) <= LIMIT, "oversize")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(obj, dict), "expected_object")
    return obj


def b64(value, size):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", value), "base64url")
    raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    require(len(raw) == size and base64.urlsafe_b64encode(raw).rstrip(b"=").decode() == value, "length")
    return raw


def verify(document, key):
    # This publisher profile contains only ASCII field names, arrays, strings,
    # booleans and safe integers. Reject values outside this JCS subset.
    def validate(v):
        if isinstance(v, dict):
            for k, x in v.items():
                require(k.isascii(), "key")
                validate(x)
        elif isinstance(v, list):
            for x in v:
                validate(x)
        else:
            require(isinstance(v, (str, bool)) or type(v) is int and abs(v) < 2**53, "value")

    body = dict(document)
    envelope = body.pop("signature")
    require(set(envelope) == {"alg", "sig"}, "envelope")
    require(envelope["alg"] == "Ed25519", "algorithm")
    validate(body)
    data = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        (path / "key").write_bytes(bytes.fromhex("302a300506032b6570032100") + b64(key, 32))
        (path / "signature").write_bytes(b64(envelope["sig"], 64))
        (path / "data").write_bytes(data)
        result = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-keyform", "DER",
                                 "-inkey", "key", "-rawin", "-in", "data", "-sigfile", "signature"],
                                cwd=path, capture_output=True, timeout=5)
        require(result.returncode == 0, "signature")


def signed(doc, domain, key, now):
    verify(doc, key)
    errors = []
    if doc["scaffold_domain"] != domain:
        errors.append("wrong_domain")
    issue, expiry = [dt.datetime.strptime(doc[name], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
                     for name in ("issued_at", "expires_at")]
    if issue > now or expiry <= issue:
        errors.append("invalid_interval")
    if expiry <= now:
        errors.append("expired")
    return errors


def trust(doc, domain, now):
    errors = signed(doc, domain, doc["scaffold_admin_public_key"], now)
    require(isinstance(doc["descriptor_id"], str) and doc["descriptor_id"].strip(), "descriptor_id")
    require(set(doc) <= {"descriptor_id", "version", "scaffold_domain", "scaffold_admin_public_key",
                         "resolver_public_keys", "bridge_owner_public_keys", "starter_bootstrap_url",
                         "bridge_discovery_url", "resolver_base_url", "software_catalog_url",
                         "issued_at", "expires_at", "signature"}, "unsupported_fields")
    require(doc["version"] == "1.0" and doc["resolver_public_keys"] and doc["bridge_owner_public_keys"], "root")
    for field in ("resolver_public_keys", "bridge_owner_public_keys"):
        require(isinstance(doc[field], list), "keys")
        for key in doc[field]:
            b64(key, 32)
    for field in ("resolver_base_url", "bridge_discovery_url", "starter_bootstrap_url"):
        url = urlsplit(doc[field])
        if (url.scheme != "https" or url.netloc not in (domain, domain + ":443")
                or url.query or url.fragment or field == "resolver_base_url" and url.path not in ("", "/")):
            errors.append("unsafe_" + field)
    if doc.get("software_catalog_url", "https://" + domain + CATALOG) != "https://" + domain + CATALOG:
        errors.append("catalog_url")
    return errors


def image_parts(index, image):
    repo = "digipomps/" + REPOS[index]
    prefix = "ghcr.io/" + repo + "@"
    require(image.startswith(prefix) and re.fullmatch("sha256:[0-9a-f]{64}", image[len(prefix):]), "image")
    return repo, image[len(prefix):]


def stack(doc):
    require(isinstance(doc["catalog_id"], str) and doc["catalog_id"].strip(), "catalog_id")
    require(set(doc) == {"catalog_id", "version", "issued_by", "issued_at", "expires_at",
                         "signature", "scaffold_domain", "artifacts"}, "catalog_fields")
    require(doc["version"] == "1.1" and len(doc["artifacts"]) == 3, "profile")
    roles = {a["installation"]["service_profile"]: a for a in doc["artifacts"]}
    ordered = [roles["cellscaffold-" + r + "-v1"] for r in ROLES]
    ids = [a["artifact_id"] for a in ordered]
    require(len(set(ids)) == 3 and all(isinstance(v, str) and v.strip() for v in ids), "artifact_id")
    result = {}
    for i, a in enumerate(ordered):
        require(set(a) == {"artifact_id", "kind", "name", "platform", "channel", "semver", "installation",
                           "dependencies", "purpose_ids", "download_url", "signing", "sha256_b64url"},
                "artifact_fields")
        require(isinstance(a["name"], str) and a["name"].strip() and isinstance(a["semver"], str), "name")
        install = a["installation"]
        require(set(install) == {"format", "image", "container_platform", "service_profile"}, "installation")
        image = install["image"]
        repo, digest = image_parts(i, image)
        require(install["format"] == "oci-image" and install["container_platform"] == "linux/amd64"
                and a["kind"] == ("scaffold-bundle" if i == 2 else "cellscaffold")
                and a["platform"] == "linux-x86_64" and a["channel"] == "stable", "platform")
        require(a["purpose_ids"] == ([PURPOSE] if i == 0 else [])
                and a["dependencies"] == ids[i+1:i+2], "graph")
        require(a["download_url"] == f"https://ghcr.io/v2/{repo}/manifests/{digest}"
                and b64(a["sha256_b64url"], 32).hex() == digest[7:], "binding")
        require(a["signing"] == [{"type": "catalog-ed25519", "identity": doc["issued_by"]}], "signer")
        result[ROLES[i]] = {"image": image, "version": a["semver"]}
    return result


def get(host, path, headers=None):
    conn = http.client.HTTPSConnection(host, timeout=12)
    try:
        conn.request("GET", path, headers=headers or {})
        response = conn.getresponse()
        raw = response.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "oversize")
        return response.status, response.headers, raw
    finally:
        conn.close()


def manifest(index, image, fetch=get):
    repo, digest = image_parts(index, image)
    path = f"/v2/{repo}/manifests/{digest}"
    headers = {"Accept": "application/vnd.oci.image.manifest.v1+json, application/vnd.oci.image.index.v1+json, "
               "application/vnd.docker.distribution.manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json"}
    code, response, raw = fetch("ghcr.io", path, headers)
    if code == 401:
        scope = "repository:" + repo + ":pull"
        expected = f'Bearer realm="https://ghcr.io/token",service="ghcr.io",scope="{scope}"'
        require(response.get("WWW-Authenticate", "").replace(", ", ",") == expected, "challenge")
        code, _, raw = fetch("ghcr.io", "/token?" + urlencode({"service": "ghcr.io", "scope": scope}))
        require(code == 200, f"anonymous_token_{code}")
        token = parse(raw)["token"]
        require(isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token), "token")
        code, response, raw = fetch("ghcr.io", path, {**headers, "Authorization": "Bearer " + token})
    require(code == 200, f"manifest_{code}")
    require("sha256:" + hashlib.sha256(raw).hexdigest() == digest, "manifest_digest")
    require(response.get("Docker-Content-Digest", digest) == digest, "registry_digest")
    require(parse(raw)["schemaVersion"] == 2, "manifest_schema")


def bind_release(decision, receipt_bytes):
    # Only the independent decision can authorize a receipt for this domain.
    require(decision["approved"] is True, "unapproved")
    require(hashlib.sha256(receipt_bytes).hexdigest() == decision["image_set_sha256"], "receipt_hash")
    receipt = parse(receipt_bytes)
    require(receipt["schemaVersion"] == "haven.release.image-set.v1"
            and receipt["attestationPresenceVerified"] is True
            and re.fullmatch("[0-9a-f]{40}", receipt["commit"])
            and receipt["commit"] == decision["commit"]
            and str(receipt["workflowRunID"]) == str(decision["workflow_run_id"]), "receipt")
    return {"domain": decision["domain"], "publisher": decision["publisher"],
            "images": {role: {"image": receipt[field], "version": decision["version"]}
                       for role, field in zip(ROLES, ("webImage", "adminImage", "nodeToolsImage"))}}


def config(domain, images):
    env = {"SPROUT_SCAFFOLD_DOMAIN": domain, "SPROUT_CELLSCAFFOLD_SERVICE_PROFILE": "cellscaffold-web-stack-v1",
           "SPROUT_CELLSCAFFOLD_PLATFORM": "linux-x86_64", "SPROUT_CELLSCAFFOLD_CONTAINER_PLATFORM": "linux/amd64",
           "SPROUT_CELLSCAFFOLD_CHANNEL": "stable", "SPROUT_CELLSCAFFOLD_KIND": "cellscaffold",
           "SPROUT_CELLSCAFFOLD_PURPOSE_IDS": json.dumps([PURPOSE]), "SPROUT_EXECUTABLE_CATALOG_TTL_SECONDS": "3600"}
    require(set(images) == set(ROLES), "roles")
    for i, prefix in enumerate(("CELLSCAFFOLD", "ADMIN", "NODE_AGENT")):
        item = images[ROLES[i]]
        image_parts(i, item["image"])
        require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?", item["version"]), "version")
        env["SPROUT_" + prefix + "_OCI_IMAGE"] = item["image"]
        env["SPROUT_" + prefix + "_VERSION"] = item["version"]
    return env


def inspect(domain, approved=None, fetch=get, now=None, prepare=False):
    realtime = now is None
    now = now or dt.datetime.now(dt.timezone.utc)
    result = {"domain": domain, "at": now.isoformat(), "verified": False, "errors": []}
    result["scope"] = "preparation" if prepare else "published metadata and manifests"
    errors = result["errors"]
    docs = {}
    if approved is not None:
        require(approved["domain"] == domain, "approval_domain")
        b64(approved["publisher"], 32)
        env = config(domain, approved["images"])
    else:
        errors.append("no_independent_approval")
    for label, route in [("root", ROOT), ("catalog", CATALOG)]:
        if prepare and label == "catalog":
            continue
        try:
            status, _, raw = fetch(domain, route)
            result[label + "_http"] = status
            require(status == 200, "http_" + str(status))
            doc = parse(raw)
            key = doc["scaffold_admin_public_key" if label == "root" else "issued_by"]
            issues = trust(doc, domain, now) if label == "root" else signed(doc, domain, key, now)
            result[label + "_expires"] = doc["expires_at"]
            if approved and key != approved["publisher"]:
                issues.append("wrong_publisher")
            errors.extend(label + ":" + issue for issue in issues)
            if not issues:
                docs[label] = doc
        except (OSError, http.client.HTTPException, subprocess.SubprocessError, KeyError, ValueError,
                AttributeError, RecursionError, TypeError) as error:
            # No HTTP bodies, credentials, public keys or arbitrary strings in evidence.
            reason = str(error) if type(error) is ValueError and re.fullmatch("[a-z0-9_]+", str(error)) else type(error).__name__
            errors.append(label + ":" + reason)
    images = None
    if prepare:
        require(approved is not None, "approval_required")
        images = approved["images"]
    elif "catalog" in docs:
        doc = docs["catalog"]
        if "root" in docs and docs["root"]["scaffold_admin_public_key"] != doc["issued_by"]:
            errors.append("publisher_mismatch")
        try:
            images = stack(doc)
            if approved and images != approved["images"]:
                errors.append("release_mismatch")
        except (KeyError, ValueError, AttributeError, TypeError):
            errors.append("invalid_stack")
    if images:
        # Even with expired discovery, diagnose anonymous visibility only on
        # fixed Digipomps repositories. This cannot grant trust or start a pull.
        result["images"] = images
        for i, role in enumerate(ROLES):
            try:
                manifest(i, images[role]["image"], fetch)
            except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError) as error:
                reason = str(error) if type(error) is ValueError and re.fullmatch("[a-z0-9_]+", str(error)) else type(error).__name__
                errors.append(role + ":" + reason)
    if realtime and not errors:
        finished = dt.datetime.now(dt.timezone.utc)
        for label, doc in docs.items():
            if finished >= dt.datetime.strptime(doc["expires_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc):
                errors.append(label + ":expired_during_check")
    if not errors and approved and images:
        result["verified"] = True
        if prepare:
            result["candidate_environment"] = env
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("environment", choices=DOMAINS)
    cli.add_argument("--approved", type=Path, help="Independent release decision, not copied from discovery")
    cli.add_argument("--image-set", type=Path, help="Exact reviewed CellScaffold image-set receipt")
    cli.add_argument("--prepare", action="store_true", help="Check root and approved manifests before catalog deployment")
    args = cli.parse_args()
    if bool(args.approved) != bool(args.image_set) or args.prepare and not args.approved:
        cli.error("supply both --approved and --image-set for release verification or preparation")
    try:
        approval = bind_release(parse(args.approved.read_bytes()), args.image_set.read_bytes()) if args.approved else None
        result = inspect(DOMAINS[args.environment], approval, prepare=args.prepare)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError):
        cli.error("Invalid approval or environment")
    print(json.dumps(result, indent=2))
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

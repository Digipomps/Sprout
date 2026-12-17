#!/usr/bin/env python3
"""Acceptance on a dedicated Linux server. No provisioning, deletion or reboot.

Use fresh only on a reserved, empty test server. After an operator restarts
the host, verify-reboot checks the original receipt without reinstalling.
"""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def stable(receipt):
    require(receipt["schema"] == "haven.sprout.service-receipt.v1" and
            receipt["status"] == "ready" and receipt["profile"] == "cellscaffold-web-stack-v1",
            "service not ready")
    for key in ("readiness", "build_matches", "login_surface", "unauthenticated_porthole_denied",
                "selected_purpose_discovery", "admin_ready", "signed_node_snapshot_ready"):
        require(receipt["checks"][key] is True, key)
    admin = receipt["admin"]
    require(admin["public_tls_verified"] is True and admin["active_trusted_agent_keys"] == 1,
            "admin trust or TLS")
    members = [receipt, admin, receipt["node"]]
    require(len({m["container_id"] for m in members}) == 3, "three independent services required")
    return dict(generation=receipt["generation"], owner=receipt["owner_uuid"],
                admin_owner=admin["owner_fingerprint"], manifest=receipt["manifest_sha256"],
                images=[m["image"] for m in members], request=receipt["request_sha256"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["fresh", "verify-reboot"])
    for name in ("binary", "sha256", "domain", "publisher", "host", "evidence"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    require(platform.system() == "Linux" and os.geteuid() == 0, "dedicated Linux admin required")
    binary = Path(args.binary).resolve(strict=True)
    require(hashlib.sha256(binary.read_bytes()).hexdigest() == args.sha256, "binary digest mismatch")
    require(re.fullmatch(r"[a-z0-9][a-z0-9.-]+[a-z0-9]", args.host), "DNS name required")
    instance = "sprout-acceptance"
    evidence = Path(args.evidence).resolve()
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    initial = evidence / "fresh.json"
    os.umask(0o077)

    def run(argv, answer=""):
        result = subprocess.run([str(binary), "server", *argv], text=True, input=answer,
                                stdout=subprocess.PIPE, timeout=1500, check=True)
        return result.stdout

    purpose = "purpose://operate-local-haven-agent"
    flags = ["--instance", instance, "--root", str(evidence / "state"), "--domain", args.domain,
             "--trusted-publisher-key", args.publisher, "--purpose", purpose, "--host", args.host]

    def verify():
        receipt = json.loads(run(["status", "--instance", instance]))
        identity = stable(receipt)
        require(receipt["instance"] == instance and receipt["catalog_publisher"] == args.publisher and
                receipt["catalog_domain"] == args.domain and receipt["purposes"] == [purpose] and
                receipt["public_origin"] == "https://" + args.host and
                receipt["admin"]["public_origin"] == "https://admin." + args.host, "wrong target")
        connection = http.client.HTTPSConnection(args.host, timeout=15)
        try:
            connection.request("GET", "/health/build")
            response = connection.getresponse()
            build = json.loads(response.read(65536))
            require(response.status == 200 and build.get("app_revision") and
                    build["app_revision"] == receipt["build"]["app_revision"], "public web build mismatch")
        finally:
            connection.close()
        return identity

    start = time.monotonic()
    if args.phase == "fresh":
        require(not os.path.lexists("/var/lib/haven-sprout") and not os.path.lexists("/var/lib/haven/sprout"),
                "existing service root, not a fresh host")
        require(sys.stdin.isatty() and sys.stdout.isatty(), "interactive administrator required")
        docker = Path("/usr/bin/docker")
        present = docker.exists()
        if present:
            require(not subprocess.check_output([str(docker), "--host", "unix:///var/run/docker.sock",
                                                 "image", "ls", "-aq"]).strip(), "image cache not empty")
        else:
            require(not os.path.lexists("/var/lib/docker"), "existing Docker data")
        evidence.mkdir(mode=0o700)
        preview = run(["plan", *flags])
        require("https://admin." + args.host in preview and not (evidence / "state").exists(), "preview")
        run(flags, "nei\n")
        require(not (evidence / "state").exists() and not os.path.lexists("/var/lib/haven-sprout"), "decline")
        require(docker.exists() == present, "declining changed system packages")
        # Only the interactive administrator may authorize APT on this host.
        subprocess.run([str(binary), "server", *flags], timeout=1500, check=True)
        require(docker.exists() and (evidence / "state").is_dir(), "installation was not approved")
        identity = verify()
        run(flags, "ja\n")
        require(verify() == identity, "repeat changed service identity or data binding")
        target = initial
    else:
        previous = json.loads(initial.read_text())
        require(previous["boot"] != boot and previous["binary"] == args.sha256, "need new boot of same candidate")
        identity = verify()
        require(previous["identity"] == identity, "reboot changed service identity or data binding")
        target = evidence / "reboot.json"
    with target.open("x") as output:
        json.dump(dict(boot=boot, binary=args.sha256, phase=args.phase, identity=identity,
                       elapsed=time.monotonic()-start), output, indent=2)
    print("PASS", args.phase, target)


if __name__ == "__main__":
    main()

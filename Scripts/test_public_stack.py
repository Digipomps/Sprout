import base64
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import check_public_stack as check


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


class DistributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.key = Path(cls.temp.name) / "test-key"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", cls.key], check=True)
        cls.pin = b64(subprocess.check_output(["openssl", "pkey", "-in", cls.key, "-pubout", "-outform", "DER"])[-32:])

    def sign(self, obj):
        obj.pop("signature", None)
        payload = self.key.parent / "data"
        payload.write_bytes(encode(obj))
        sig = subprocess.check_output(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", self.key, "-in", payload])
        obj["signature"] = {"alg": "Ed25519", "sig": b64(sig)}

    def setUp(self):
        self.domain = check.DOMAINS["prod"]
        base = "https://" + self.domain
        shared = dict(scaffold_domain=self.domain, issued_at="2026-12-21T08:00:00Z", expires_at="2026-12-21T09:00:00Z")
        self.now = dt.datetime(2026, 12, 21, 8, 30, tzinfo=dt.timezone.utc)
        self.root = dict(shared, version="1.0", descriptor_id="test", scaffold_admin_public_key=self.pin,
                         resolver_public_keys=[self.pin], bridge_owner_public_keys=[self.pin],
                         resolver_base_url=base, bridge_discovery_url=base + "/v1/bridges/query",
                         starter_bootstrap_url=base + "/v1/resolver/starter-auth/intent")
        self.catalog = dict(shared, version="1.1", catalog_id="test", issued_by=self.pin, artifacts=[])
        self.manifests = {}
        for i, role in enumerate(check.ROLES):
            raw = encode(dict(schemaVersion=2, testRole=role))
            sha = hashlib.sha256(raw)
            repo = "digipomps/" + check.REPOS[i]
            image = "ghcr.io/" + repo + "@sha256:" + sha.hexdigest()
            path = "/v2/" + repo + "/manifests/sha256:" + sha.hexdigest()
            self.manifests[path] = raw
            self.catalog["artifacts"].append(dict(
                installation=dict(format="oci-image", service_profile="cellscaffold-" + role + "-v1",
                                  image=image, container_platform="linux/amd64"), artifact_id=role,
                dependencies=list(check.ROLES[i+1:i+2]), platform="linux-x86_64", name=role,
                sha256_b64url=b64(sha.digest()), kind="scaffold-bundle" if i == 2 else "cellscaffold",
                channel="stable", semver="2026.12.21", download_url="https://ghcr.io" + path,
                purpose_ids=[check.PURPOSE] if not i else [], signing=[dict(type="catalog-ed25519", identity=self.pin)]))
        self.sign(self.root)
        self.sign(self.catalog)
        self.approval = dict(domain=self.domain, publisher=self.pin, images=copy.deepcopy(check.stack(self.catalog)))
        self.called = []

    def get(self, host, path, headers=None):
        self.called.append((host, path))
        if host == self.domain:
            return 200, {}, encode({check.ROOT: self.root, check.CATALOG: self.catalog}[path])
        self.assertEqual(host, "ghcr.io")
        return 200, {}, self.manifests[path]

    def inspect(self, prepare=False):
        return check.inspect(self.domain, self.approval, self.get, self.now, prepare)

    def test_verified_without_any_server_mutation(self):
        self.assertTrue(self.inspect()["verified"])
        self.called.clear()
        out = self.inspect(True)
        self.assertNotIn((self.domain, check.CATALOG), self.called)
        env = out["candidate_environment"]
        self.assertEqual(env["SPROUT_SCAFFOLD_DOMAIN"], self.domain)
        self.assertEqual(sum(k.endswith("_OCI_IMAGE") for k in env), 3)
        self.assertEqual(json.loads(env["SPROUT_CELLSCAFFOLD_PURPOSE_IDS"]), [check.PURPOSE])
        self.assertNotIn(self.pin, str(env))

    def test_approval_is_independent(self):
        self.approval = None
        self.assertFalse(self.inspect()["verified"])
        with self.assertRaises(ValueError):
            self.inspect(True)

    def test_receipt_cannot_be_replaced_or_authorize_itself(self):
        images = self.approval["images"]
        receipt = dict(schemaVersion="haven.release.image-set.v1", attestationPresenceVerified=True,
                       commit="a" * 40, workflowRunID="52", webImage=images["web-stack"]["image"],
                       adminImage=images["admin"]["image"], nodeToolsImage=images["node-agent"]["image"])
        raw = encode(receipt)
        decision = dict(domain=self.domain, publisher=self.pin, version="2026.12.21", commit=receipt["commit"],
                        workflow_run_id="52", image_set_sha256=hashlib.sha256(raw).hexdigest(), approved=True)
        self.assertEqual(check.bind_release(decision, raw), self.approval)
        for patch in [dict(approved=False), dict(commit="b" * 40), dict(workflow_run_id="53")]:
            with self.assertRaises(ValueError):
                check.bind_release({**decision, **patch}, raw)
        with self.assertRaisesRegex(ValueError, "receipt_hash"):
            check.bind_release(decision, raw + b"\n")
        unverified = encode({**receipt, "attestationPresenceVerified": False})
        decision["image_set_sha256"] = hashlib.sha256(unverified).hexdigest()
        with self.assertRaisesRegex(ValueError, "receipt"):
            check.bind_release(decision, unverified)

    def test_wrong_owner(self):
        self.approval["publisher"] = b64(bytes(32))
        self.assertIn("root:wrong_publisher", self.inspect()["errors"])
        self.assertNotIn("candidate_environment", self.inspect(True))

    def test_expiry_and_wrong_domain(self):
        self.root["scaffold_domain"] = check.DOMAINS["staging"]
        self.root["expires_at"] = "2026-12-21T08:30:00Z"
        self.sign(self.root)
        self.assertEqual(self.inspect()["errors"], ["root:wrong_domain", "root:expired"])

    def test_tampered_metadata(self):
        self.root["descriptor_id"] = "tampered"
        self.catalog["catalog_id"] = "tampered"
        self.assertEqual(self.inspect()["errors"], ["root:signature", "catalog:signature"])

    def test_cross_domain_route(self):
        self.root["software_catalog_url"] = "https://staging.haven.digipomps.org" + check.CATALOG
        self.sign(self.root)
        self.assertIn("root:catalog_url", self.inspect()["errors"])
        self.assertFalse(any(host == check.DOMAINS["staging"] for host, _ in self.called))

    def test_duplicate_and_unexpected_dependency(self):
        with self.assertRaisesRegex(ValueError, "duplicate_key"):
            check.parse(b'{"keys":[],"keys":[]}')
        self.catalog["artifacts"][1]["dependencies"] = []
        self.sign(self.catalog)
        self.assertIn("invalid_stack", self.inspect()["errors"])

    def test_missing_required_field_even_if_signed(self):
        del self.root["descriptor_id"]
        del self.catalog["artifacts"][2]["name"]
        self.sign(self.root)
        self.sign(self.catalog)
        self.assertFalse(self.inspect()["verified"])
        self.assertNotIn("candidate_environment", self.inspect(True))

    def test_absent_catalog_cannot_be_considered_published(self):
        def fetch(host, path, headers=None):
            if path == check.CATALOG:
                return 404, {}, b""
            return self.get(host, path, headers)
        result = check.inspect(self.domain, self.approval, fetch, self.now)
        self.assertEqual(result["errors"], ["catalog:http_404"])
        self.assertFalse(result["verified"])

    def test_registry_rejected_before_network(self):
        self.approval["images"]["admin"]["image"] = "example.org/foreign@sha256:" + "0" * 64
        with self.assertRaises(ValueError):
            self.inspect(True)
        self.assertFalse(self.called)

    def test_digest_and_release_mismatch(self):
        self.approval["images"]["admin"]["version"] = "2026.12.22"
        self.manifests[next(iter(self.manifests))] += b" "
        self.assertEqual(self.inspect()["errors"], ["release_mismatch", "web-stack:manifest_digest"])
        self.assertNotIn("candidate_environment", self.inspect(True))

    def test_challenge_public_private_and_wrong_realm(self):
        raw = next(iter(self.manifests.values()))
        image = self.approval["images"]["web-stack"]["image"]
        realm = "https://ghcr.io/token"
        private = False

        def exchange(host, path, headers=None):
            self.assertEqual(host, "ghcr.io")
            if path.startswith("/token?"):
                return (401, {}, b"") if private else (200, {}, b'{"token":"demo"}')
            if headers.get("Authorization") == "Bearer demo":
                return 200, {}, raw
            challenge = f'Bearer realm="{realm}",service="ghcr.io",scope="repository:digipomps/cellscaffold-web:pull"'
            return 401, {"WWW-Authenticate": challenge}, b""

        check.manifest(0, image, exchange)
        private = True
        with self.assertRaisesRegex(ValueError, "anonymous_token_401"):
            check.manifest(0, image, exchange)
        realm = "https://example.org/token"
        with self.assertRaisesRegex(ValueError, "challenge"):
            check.manifest(0, image, exchange)


if __name__ == "__main__":
    unittest.main()

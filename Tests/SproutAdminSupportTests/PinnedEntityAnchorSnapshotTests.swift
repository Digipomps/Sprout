import Foundation
import XCTest
import SproutAdminSupport
import SproutCore
import SproutCrypto
import SproutResolverAdapter

final class PinnedEntityAnchorSnapshotTests: XCTestCase {
    private let operatorSeed = Ed25519.generateSeed()
    private let agentSeed = Ed25519.generateSeed()

    private func publicKey(_ seed: Data) throws -> String {
        Base64URL.encode(try Ed25519KeyPair(seed: seed).publicKeyData)
    }

    private func link(domain: String, signers: [Data]? = nil) throws -> Data {
        var link = EntityLinkContract(
            contract_id: "elc_test", domain_a: domain, pubkey_a: try publicKey(operatorSeed),
            domain_b: domain, pubkey_b: try publicKey(agentSeed), scope: "same-entity",
            created_at: "2026-11-10T11:54:25Z", revocation: .init(mode: "either-party"), signatures: [])
        let payload = try link.canonicalPayloadData()
        link.signatures = try (signers ?? [operatorSeed, agentSeed]).map {
            EntityLinkSignature(by_pubkey: try publicKey($0), alg: "Ed25519",
                                sig: try Ed25519.signBase64URL(data: payload, seedBase64URL: Base64URL.encode($0)))
        }
        return try JSONEncoder().encode(link)
    }

    private func create(
        _ f: SameOwnerFixture, link data: Data, digest: String? = nil, domain: String? = nil,
        anchored: String? = nil, pins: ScaffoldTrustRootSameOwnerRenewalOwnerPins? = nil,
        entityID: String = "entity-1", lifetime: TimeInterval = 29 * 86_400, now: Date = Date()
    ) throws -> EntityAnchorSnapshot {
        try PinnedEntityAnchorSnapshot.create(
            entityLinkData: data, expectedEntityLinkSHA256: digest ?? SameOwnerFixture.sha256(data),
            scaffoldDomain: domain ?? f.domain, entityID: entityID,
            anchoredPublicKey: try anchored ?? publicKey(operatorSeed), vaultPaths: f.paths,
            ownerPins: pins ?? f.pins(), snapshotID: "snapshot-1",
            expiresAt: now.addingTimeInterval(lifetime), now: now)
    }

    func testSignedSnapshotAdmitsAgentOnlyThroughReviewedLink() throws {
        let f = try SameOwnerFixture(now: Date()); defer { f.remove() }
        let vaultBefore = try Data(contentsOf: f.vaultURL)
        let snapshot = try create(f, link: link(domain: f.domain))

        XCTAssertTrue(try snapshot.verifySignature())
        XCTAssertEqual(snapshot.admin_public_key, Base64URL.encode(f.owner.publicKey))
        XCTAssertEqual(snapshot.entities.count, 1)
        let record = try XCTUnwrap(snapshot.entities.first)
        let agent = try publicKey(agentSeed), member = try publicKey(operatorSeed)
        XCTAssertEqual(record.identities.map(\.identity_public_key), [member])
        XCTAssertFalse(record.containsIdentity(agent, domain: f.domain))

        let contract = try JSONDecoder().decode(EntityLinkContract.self, from: link(domain: f.domain))
        let evidence = try EntityLinkEvidence(evidence_kind: .mutualLinkContract, contract: contract, note: nil).resolverSummary()
        XCTAssertTrue(record.acceptsEvidence(evidence, subjectIdentityPublicKey: agent))
        XCTAssertFalse(record.acceptsEvidence(evidence, subjectIdentityPublicKey: try publicKey(Ed25519.generateSeed())))
        XCTAssertEqual(try Data(contentsOf: f.vaultURL), vaultBefore)
    }

    func testRejectsUnreviewedOrInvalidLink() throws {
        let f = try SameOwnerFixture(now: Date()); defer { f.remove() }
        let valid = try link(domain: f.domain)
        func expect(_ error: PinnedEntityAnchorSnapshotError, _ body: @autoclosure () throws -> EntityAnchorSnapshot) {
            XCTAssertThrowsError(try body()) { XCTAssertEqual($0 as? PinnedEntityAnchorSnapshotError, error) }
        }
        expect(.entityLinkDigestMismatch, try create(f, link: valid, digest: String(repeating: "0", count: 64)))
        expect(.invalidEntityLink, try create(f, link: link(domain: f.domain, signers: [operatorSeed])))
        expect(.domainMismatch, try create(f, link: link(domain: "other.example.test")))
        expect(.anchoredKeyNotInLink, try create(f, link: valid, anchored: publicKey(Ed25519.generateSeed())))
        expect(.invalidIdentifier, try create(f, link: valid, entityID: " "))
        expect(.invalidValidity, try create(f, link: valid, lifetime: 31 * 86_400))
        expect(.invalidValidity, try create(f, link: valid, lifetime: -1))
    }

    func testRejectsWrongOwnerOrVault() throws {
        let f = try SameOwnerFixture(now: Date()); defer { f.remove() }
        let valid = try link(domain: f.domain)
        for (pins, expected) in [
            (f.pins(vaultHash: String(repeating: "0", count: 64)), ScaffoldTrustRootSameOwnerRenewalError.vaultDigestMismatch),
            (f.pins(uuid: UUID().uuidString), .ownerBindingMismatch),
            (f.pins(fingerprint: Hashing.sha256Base64URL(Data("other".utf8))), .ownerBindingMismatch)
        ] {
            XCTAssertThrowsError(try create(f, link: valid, pins: pins)) {
                XCTAssertEqual($0 as? ScaffoldTrustRootSameOwnerRenewalError, expected)
            }
        }
    }

    func testCLIRequiresEveryPinAndNeverOverwrites() throws {
        let f = try SameOwnerFixture(now: Date()); defer { f.remove() }
        let data = try link(domain: f.domain)
        try data.write(to: f.file("link.json"))
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let binary = ProcessInfo.processInfo.environment["SPROUT_ADMIN_TEST_BINARY"] ?? root.appendingPathComponent(".build/debug/sprout-admin").path
        let output = f.file("snapshot.json")
        let args = ["entity-anchor", "create-from-pinned-v2-vault", "--entity-link", f.file("link.json").path,
                    "--expected-entity-link-sha256", SameOwnerFixture.sha256(data), "--scaffold-domain", f.domain,
                    "--entity-id", "entity-1", "--anchored-public-key", try publicKey(operatorSeed),
                    "--expected-owner-uuid", f.owner.uuid, "--expected-owner-context", "Scaffold",
                    "--expected-owner-fingerprint", f.pins().signingKeyFingerprintDigest,
                    "--expected-vault-sha256", f.vaultHash, "--vault-file", f.vaultURL.path,
                    "--master-key-file", f.keyURL.path, "--snapshot-id", "snapshot-1",
                    "--expires-at", ISO8601DateFormatter().string(from: Date().addingTimeInterval(86_400)),
                    "--out", output.path]
        func run(_ args: [String]) throws -> Int32 {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: binary)
            process.arguments = args
            process.standardOutput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
            try process.run()
            process.waitUntilExit()
            return process.terminationStatus
        }
        for index in stride(from: 2, to: args.count, by: 2) {
            var missing = args
            missing.removeSubrange(index...(index + 1))
            XCTAssertNotEqual(try run(missing), 0, args[index])
            XCTAssertFalse(FileManager.default.fileExists(atPath: output.path))
        }
        XCTAssertEqual(try run(args), 0)
        XCTAssertTrue(try JSONDecoder().decode(EntityAnchorSnapshot.self, from: Data(contentsOf: output)).verifySignature())
        XCTAssertNotEqual(try run(args), 0, "must never overwrite existing output")
    }
}

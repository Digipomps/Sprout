import Foundation
import SproutCore
import SproutCrypto
import SproutResolverAdapter

public enum PinnedEntityAnchorSnapshotError: Error, Equatable, CustomStringConvertible {
    case invalidPins, entityLinkDigestMismatch, invalidEntityLink, domainMismatch
    case anchoredKeyNotInLink, invalidIdentifier, invalidValidity

    public var description: String {
        switch self {
        case .invalidPins: return "Explicit valid owner UUID, Scaffold context, fingerprint digest and lowercase SHA256 pins are required."
        case .entityLinkDigestMismatch: return "The entity link does not match the reviewed SHA256 pin."
        case .invalidEntityLink: return "The entity link must join two different keys and carry both valid signatures."
        case .domainMismatch: return "Both sides of the entity link must belong to the scaffold domain."
        case .anchoredKeyNotInLink: return "The anchored public key is not a party to the entity link."
        case .invalidIdentifier: return "The entity ID and snapshot ID must be nonempty and canonical."
        case .invalidValidity: return "The expiry must be after now and within 30 days."
        }
    }
}

/// Signs the scaffold's entity-anchor snapshot with the owner in a current v2 vault.
/// The snapshot admits exactly one reviewed, mutually signed entity link: one key is
/// anchored as a member and the other is admitted only through that link.
public enum PinnedEntityAnchorSnapshot {
    public static func create(
        entityLinkData: Data,
        expectedEntityLinkSHA256: String,
        scaffoldDomain: String,
        entityID: String,
        anchoredPublicKey: String,
        vaultPaths: VaporVaultPaths,
        ownerPins: ScaffoldTrustRootSameOwnerRenewalOwnerPins,
        snapshotID: String,
        expiresAt: Date,
        now: Date = Date()
    ) throws -> EntityAnchorSnapshot {
        typealias Vault = ScaffoldTrustRootSameOwnerRenewal
        guard UUID(uuidString: ownerPins.uuid) != nil, ownerPins.context == "Scaffold",
              Vault.isSHA256(ownerPins.encryptedVaultSHA256), Vault.isSHA256(expectedEntityLinkSHA256) else {
            throw PinnedEntityAnchorSnapshotError.invalidPins
        }
        guard Vault.sha256Hex(entityLinkData) == expectedEntityLinkSHA256 else {
            throw PinnedEntityAnchorSnapshotError.entityLinkDigestMismatch
        }
        guard Vault.canonicalToken(entityID, maximum: 256), Vault.canonicalToken(snapshotID, maximum: 256) else {
            throw PinnedEntityAnchorSnapshotError.invalidIdentifier
        }
        guard expiresAt > now,
              expiresAt.timeIntervalSince(now) <= ScaffoldTrustRootDescriptorBuilder.maximumRenewalValidity else {
            throw PinnedEntityAnchorSnapshotError.invalidValidity
        }
        let link = try JSONDecoder().decode(EntityLinkContract.self, from: entityLinkData)
        guard link.pubkey_a != link.pubkey_b, try link.verifyMutualSignatures() else {
            throw PinnedEntityAnchorSnapshotError.invalidEntityLink
        }
        guard link.domain_a == scaffoldDomain, link.domain_b == scaffoldDomain else {
            throw PinnedEntityAnchorSnapshotError.domainMismatch
        }
        guard [link.pubkey_a, link.pubkey_b].contains(anchoredPublicKey) else {
            throw PinnedEntityAnchorSnapshotError.anchoredKeyNotInLink
        }

        let maximumVaultSize = 64 * 1_024 * 1_024
        let encrypted = try Vault.boundedRead(vaultPaths.vaultFileURL, maximum: maximumVaultSize)
        guard Vault.sha256Hex(encrypted) == ownerPins.encryptedVaultSHA256 else {
            throw ScaffoldTrustRootSameOwnerRenewalError.vaultDigestMismatch
        }
        let identities = try Vault.decodePinnedV2Vault(encrypted, masterKeyURL: vaultPaths.masterKeyFileURL)
        guard let owner = identities.first(where: { $0.uuid == ownerPins.uuid && $0.identityContext == ownerPins.context }),
              Hashing.sha256Base64URL(Data("EdDSA:Curve25519:\(owner.publicKey.base64EncodedString())".utf8))
                == ownerPins.signingKeyFingerprintDigest else {
            throw ScaffoldTrustRootSameOwnerRenewalError.ownerBindingMismatch
        }

        return try EntityAnchorSnapshotBuilder.buildSignedSnapshot(
            scaffoldDomain: scaffoldDomain,
            adminIdentity: VaporVaultIdentityRecord(
                uuid: owner.uuid, displayName: owner.displayName, identityContext: owner.identityContext,
                publicKey: owner.publicKey, privateKey: owner.privateKey),
            snapshotID: snapshotID,
            issuedAt: now,
            expiresAt: expiresAt,
            entities: [EntityAnchorEntityRecord(
                entity_id: entityID,
                identities: [EntityAnchorIdentityMember(
                    identity_public_key: anchoredPublicKey, domain: scaffoldDomain,
                    added_at: ISO8601DateFormatter().string(from: now), source_contract_id: link.contract_id)],
                accepted_entity_link_contract_ids: [link.contract_id])]
        )
    }
}

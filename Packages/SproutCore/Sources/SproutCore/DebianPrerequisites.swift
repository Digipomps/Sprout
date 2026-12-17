import Foundation
#if canImport(Glibc)
import Glibc
#elseif canImport(Musl)
import Musl
#endif

/// Host changes are separate from the catalog's software authority. Neither a
/// catalog field nor an argument can supply package names or an executable.
public struct DebianPrerequisites: Equatable, Sendable {
    public let packages: [String]
    public let version: Int

    public static func current() -> Self? {
        #if os(Linux)
        guard let release = try? String(contentsOfFile: "/etc/os-release", encoding: .utf8),
              FileManager.default.isExecutableFile(atPath: "/usr/bin/apt-get") else { return nil }
        let missing = ScaffoldServiceController.missingHostTools()
        let daemon = ["/usr/sbin/dockerd", "/usr/bin/dockerd", "/usr/local/bin/dockerd"]
            .contains(where: FileManager.default.isExecutableFile(atPath:))
        return plan(release: release, missing: missing, daemon: daemon)
        #else
        return nil
        #endif
    }

    static func plan(release: String, missing: [String], daemon: Bool) -> Self? {
        let lines = Set(release.split(separator: "\n").map(String.init))
        guard lines.contains("ID=debian") || lines.contains("ID=\"debian\""),
              let version = [12, 13].first(where: {
                  lines.contains("VERSION_ID=\($0)") || lines.contains("VERSION_ID=\"\($0)\"")
              }) else { return nil }
        var packages = [String]()
        for name in ["python3", "openssl", "libjemalloc2"] where missing.contains(name) { packages.append(name) }
        if missing.contains("unshare") || missing.contains("setpriv") { packages.append("util-linux") }
        if !daemon || (version == 12 && missing.contains("docker")) { packages.append("docker.io") }
        if version == 13 && missing.contains("docker") { packages.append("docker-cli") }
        return packages.isEmpty ? nil : Self(packages: packages, version: version)
    }

    public func install(confirmation: String) throws {
        #if os(Linux)
        guard geteuid() == 0 else { throw ScaffoldServiceError.rootRequired }
        guard confirmation == "installer", isatty(STDIN_FILENO) == 1, isatty(STDOUT_FILENO) == 1,
              Self.current() == self else { throw ScaffoldServiceError.invalidConfiguration }
        for args in [["update", "--error-on=any"],
                     ["install", "--no-remove", "--no-upgrade", "--no-install-recommends", "-y"] + packages] {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/apt-get")
            process.arguments = args
            process.environment = ["PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "DEBIAN_FRONTEND": "noninteractive",
                                   "LANG": "C.UTF-8", "HOME": "/root"]
            process.currentDirectoryURL = URL(fileURLWithPath: "/")
            process.standardInput = FileHandle.nullDevice
            try process.run()
            process.waitUntilExit()
            guard process.terminationStatus == 0 else {
                throw ScaffoldServiceError.packageInstallationFailed(process.terminationStatus)
            }
        }
        #else
        throw ScaffoldServiceError.unsupportedPlatform
        #endif
    }
}

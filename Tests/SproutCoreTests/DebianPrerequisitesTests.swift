import XCTest
@testable import SproutCore

final class DebianPrerequisitesTests: XCTestCase {
    func testDebianDockerPackageSplitAndFixedNames() {
        let missing = ["docker", "openssl", "setpriv", "unshare", "arbitrary-name"]
        XCTAssertEqual(DebianPrerequisites.plan(release: "ID=debian\nVERSION_ID=\"13\"",
            missing: missing, daemon: false)?.packages, ["openssl","util-linux","docker.io","docker-cli"])
        XCTAssertEqual(DebianPrerequisites.plan(release: "ID=debian\nVERSION_ID=12",
            missing: missing, daemon: false)?.packages, ["openssl","util-linux","docker.io"])
        XCTAssertNil(DebianPrerequisites.plan(release: "ID=ubuntu\nVERSION_ID=13", missing: missing, daemon: false))
        XCTAssertNil(DebianPrerequisites.plan(release: "ID=debian\nVERSION_ID=99", missing: missing, daemon: false))
    }

    func testNeverReinstallsForStoppedDaemon() {
        let release = "ID=debian\nVERSION_ID=13"
        XCTAssertNil(DebianPrerequisites.plan(release: release, missing: ["lokal Docker-tjeneste"], daemon: true))
        XCTAssertEqual(DebianPrerequisites.plan(release: release, missing: ["docker"], daemon: true)?.packages, ["docker-cli"])
        XCTAssertEqual(DebianPrerequisites.plan(release: release, missing: ["libjemalloc2"], daemon: false)?.packages,
                       ["libjemalloc2", "docker.io"])
    }
}

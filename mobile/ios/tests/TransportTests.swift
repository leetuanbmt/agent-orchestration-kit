import Foundation
#if canImport(Glibc)
import Glibc
#elseif canImport(Darwin)
import Darwin
#endif

/// Host-independent policy checks plus optional real TLS integration.
@main
struct TransportTests {
    @MainActor
    static func main() async throws {
        let token = String(repeating: "a", count: 43)
        let value = "bridge_session=" + token
        let header = value + "; Secure; HttpOnly; SameSite=Strict; Path=/"
        precondition(CompanionClient.pairingCookie(header) == value)
        for invalid in [
            value + "; HttpOnly; SameSite=Strict; Path=/",
            value + "; Secure; SameSite=Strict; Path=/",
            value + "; Secure; HttpOnly; SameSite=Lax; Path=/",
            value + "; Secure; HttpOnly; SameSite=Strict; Path=/api",
            value + "; Secure; HttpOnly; SameSite=Strict; Path=/; Domain=other.test",
            value + "; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600",
            header + ", other_cookie=value",
            "bridge_session=bad+token; Secure; HttpOnly; SameSite=Strict; Path=/",
            "other=" + token + "; Secure; HttpOnly; SameSite=Strict; Path=/"
        ] {
            precondition(CompanionClient.pairingCookie(invalid) == nil)
        }
        precondition(CompanionClient.validProject("a0123456789b"))
        precondition(!CompanionClient.validProject("../123456789"))
        precondition(CompanionClient.validTask("T0001"))
        precondition(!CompanionClient.validTask("T0001/log"))
        let pid = "a0123456789b"
        let project: [String: Any] = ["pid": pid, "name": "project", "root": "/fixture", "branch": "develop",
                                      "root_missing": false]
        let task: [String: Any] = ["pid": pid, "task_id": "T0001", "objective": "inspect", "state": "REVIEW"]
        let base: [String: Any] = ["generated_at": 1.0, "projects": [project], "attention": [], "tasks": [task],
                                   "requests": [], "running": [], "actions": false, "accounts": [], "switches": []]
        func decodeOverview(_ value: [String: Any]) throws -> Overview {
            try JSONDecoder().decode(Overview.self, from: JSONSerialization.data(withJSONObject: value))
        }
        try CompanionClient.validateOverview(decodeOverview(base))
        for changes: [String: Any] in [
            ["actions": true],
            ["accounts": [["name": "unexpected"]]],
            ["switches": [["name": "unexpected"]]],
            ["projects": [project, project]],
            ["tasks": [task.merging(["pid": "000000000000"], uniquingKeysWith: { _, b in b })]],
            ["tasks": [task.merging(["task_id": "T0001/log"], uniquingKeysWith: { _, b in b })]],
            ["attention": [["pid": "000000000000", "task_id": "T0001", "objective": "foreign", "kind": "blocked"]]],
            ["running": [["pid": pid, "task_id": "T0001/log"]]],
            ["requests": [["pid": pid, "id": "W0001/steps", "name": "invalid", "done": 0, "total": 1]]]
        ] {
            do {
                try CompanionClient.validateOverview(decodeOverview(base.merging(changes, uniquingKeysWith: { _, b in b })))
                fatalError("Invalid observer contract accepted")
            } catch CompanionError.invalidResponse { }
        }
        let record = try decodeOverview(base)
        precondition(record.containsTask(pid, "T0001") && !record.containsTask("000000000000", "T0001"))
        let detailBase: [String: Any] = ["task_id": "T0001", "objective": "inspect", "state": "REVIEW",
            "checks": [], "scope_violations": [], "files": [], "reviews": [], "attempts": [], "final": ""]
        for command in ["aok result T0001", "aok approve T0001", "aok resume T0001",
                        "aok resume T0001 --fresh-session", "aok result T0002", "aok result T0001; echo unexpected"] {
            let object = detailBase.merging(["command": command], uniquingKeysWith: { _, b in b })
            let detail = try JSONDecoder().decode(TaskEvidence.self, from: JSONSerialization.data(withJSONObject: object))
            precondition(detail.safeResultCommand == (command == "aok result T0001" ? command : nil))
        }
        print("Native Swift transport policy: 31 checks PASS")
        if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--reject-tls" {
            let client = CompanionClient(origin: try Origin(CommandLine.arguments[2]))
            defer { client.close() }
            do {
                try await client.probe()
                fatalError("Untrusted/mismatched TLS was accepted")
            } catch let error as URLError {
                // FoundationNetworking can map a certificate failure to a
                // generic URL error. The fixture independently requires the
                // server's TLS alert, not just this client exception.
                print("TLS_REJECTION_PASS code=\(error.code.rawValue)")
            }
            return
        }
        guard CommandLine.arguments.count == 2 else { return }

        // Code is provided via stdin and never echoed or included in arguments.
        let endpoint = CommandLine.arguments[1]
        guard let code = readLine() else { fatalError("Missing one-use code") }
        let client = CompanionClient(origin: try Origin(endpoint))
        defer { client.close() }
        try await client.probe()
        do {
            _ = try await client.overview()
            fatalError("Overview without cookie succeeded")
        } catch CompanionError.sessionExpired { }
        do {
            try await client.pair(code: "wrong-code")
            fatalError("Invalid code accepted")
        } catch CompanionError.rejectedCode { }
        try await client.pair(code: code)
        let overview = try await client.overview()
        precondition(!overview.actions && overview.projects.count == 2)
        guard let review = overview.projects.first(where: { $0.name == "readiness-project" }),
              let blocked = overview.projects.first(where: { $0.name == "security-project" }) else {
            fatalError("Wrong selected projects")
        }
        let accepted = try await client.task(project: review.pid, id: "T0001")
        let stopped = try await client.task(project: blocked.pid, id: "T0001")
        let request = try await client.workflow(project: review.pid, id: "T0001")
        precondition(request.pid == review.pid && request.id == "T0001" && request.tasks.map(\.task_id) == ["T0001"])
        precondition(accepted.state == "REVIEW" && accepted.checks.count == 1 && accepted.checks[0].passed == true && accepted.safeResultCommand == "aok result T0001")
        precondition(stopped.state == "BLOCKED" && stopped.checks.isEmpty &&
                     stopped.scope_violations.contains(where: { $0.contains(".env") }))
        do {
            _ = try await client.task(project: "000000000000", id: "T0001")
            fatalError("Unselected project accepted")
        } catch CompanionError.unauthorizedScope { }
        print("TLS_PAIR_AND_SCOPE_PASS")
        fflush(stdout)
        // Host fixture expires the session on demand, then acknowledges stdin.
        guard readLine() == "expire" else { fatalError("Missing expiry signal") }
        do {
            _ = try await client.overview()
            fatalError("Expired session returned overview")
        } catch CompanionError.sessionExpired { }
        client.close()
        do {
            _ = try await client.overview()
            fatalError("Disconnected client returned data")
        } catch CompanionError.disconnected { }
        let replay = CompanionClient(origin: try Origin(endpoint))
        defer { replay.close() }
        do {
            try await replay.pair(code: code)
            fatalError("Used pairing code redeemed again")
        } catch CompanionError.rejectedCode { }
        print("TLS_EXPIRY_AND_DISCONNECT_PASS")
    }
}

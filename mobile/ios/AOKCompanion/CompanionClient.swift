import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

// Explicit native transport. There is no WebKit cookie store, persistence,
// redirect following, credential forwarding to a second origin, or action API.
private final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        #if canImport(Security)
        let isServerTrust = challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust
        #else
        let isServerTrust = challenge.protectionSpace.authenticationMethod == "NSURLAuthenticationMethodServerTrust"
        #endif
        completionHandler(isServerTrust ? .performDefaultHandling : .cancelAuthenticationChallenge, nil)
    }
}

enum CompanionError: LocalizedError {
    case invalidResponse, rejectedCode, sessionExpired, unauthorizedScope, disconnected
    var errorDescription: String? {
        switch self {
        case .invalidResponse: return "The host did not return the expected AOK response."
        case .rejectedCode: return "Pairing code rejected. Check the code or restart the companion host."
        case .sessionExpired: return "Session expired. Restart the companion host and pair again."
        case .unauthorizedScope: return "This task is outside the current workspace scope."
        case .disconnected: return "The connection has ended."
        }
    }
}

struct Project: Decodable, Identifiable {
    let pid: String
    let name: String
    let root: String
    let branch: String?
    let root_missing: Bool
    let error: String?
    var id: String { pid }
}

struct TaskSummary: Decodable, Identifiable {
    let pid: String
    let task_id: String
    let objective: String
    let state: String
    let exception: String?
    let reason: String?
    var id: String { "\(pid):\(task_id)" }
}

struct Attention: Decodable, Identifiable {
    let pid: String
    let task_id: String
    let objective: String
    let kind: String
    let reason: String?
    var id: String { "\(pid):\(task_id)" }
}

struct RunningTask: Decodable {
    let pid: String
    let task_id: String
}

struct Workflow: Decodable, Identifiable {
    let pid: String
    let id: String
    let name: String
    let done: Int
    let total: Int
}

struct WithheldRecord: Decodable {}

struct Overview: Decodable {
    let generated_at: Double
    let projects: [Project]
    let attention: [Attention]
    let tasks: [TaskSummary]
    let requests: [Workflow]
    let running: [RunningTask]
    let actions: Bool
    let accounts: [WithheldRecord]
    let switches: [WithheldRecord]
    func project(_ pid: String) -> Project? { projects.first { $0.pid == pid } }
    func containsTask(_ pid: String, _ id: String) -> Bool {
        tasks.contains { $0.pid == pid && $0.task_id == id } ||
        attention.contains { $0.pid == pid && $0.task_id == id } ||
        running.contains { $0.pid == pid && $0.task_id == id }
    }
    func containsWorkflow(_ pid: String, _ id: String) -> Bool {
        requests.contains { $0.pid == pid && $0.id == id }
    }
}

struct WorkflowDetail: Decodable {
    struct Step: Decodable {
        let task_id: String
        let objective: String
        let stage: String?
        let exception: String?
    }
    let id: String
    let pid: String
    let name: String
    let done: Int
    let total: Int
    let tasks: [Step]
}

struct TaskEvidence: Decodable {
    struct Check: Decodable {
        let command: String
        let passed: Bool?
        let error: String
    }
    struct Review: Decodable {
        let decision: String?
        let notes: String
        let actor: String?
        let ts: Double?
    }
    struct Attempt: Decodable {
        let n: Int
        let kind: String?
        let outcome: String?
        let exit_code: Int?
    }
    let task_id: String
    let objective: String
    let state: String
    let exception: String?
    let risk_level: String?
    let failure: String?
    let checks: [Check]
    let scope_violations: [String]
    let files: [String]
    let reviews: [Review]
    let attempts: [Attempt]
    let final: String
    let command: String?
    let scope_assurance: String?
    let workspace_policy: String?
    // The native observer may only suggest the exact read-only result command.
    // Host-originated approve/resume instructions remain host-only.
    var safeResultCommand: String? {
        let expected = "aok result " + task_id
        return command == expected ? expected : nil
    }
}

@MainActor
final class CompanionClient {
    let origin: Origin
    private let session: URLSession
    private var cookie: String?
    private var closed = false

    init(origin: Origin) {
        self.origin = origin
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.urlCache = nil
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.timeoutIntervalForRequest = 15
        config.timeoutIntervalForResource = 30
        session = URLSession(configuration: config, delegate: NoRedirects(), delegateQueue: nil)
    }

    func close() {
        closed = true
        cookie = nil
        session.invalidateAndCancel()
    }

    func cancelRequests() {
        session.getAllTasks { tasks in tasks.forEach { $0.cancel() } }
    }

    private func send(_ path: String, body: Data? = nil, authenticated: Bool = false) async throws -> (Data, HTTPURLResponse) {
        guard !closed, let url = URL(string: path, relativeTo: origin.url)?.absoluteURL,
              origin.permits(url), url.path == path, url.query == nil, url.fragment == nil else {
            throw CompanionError.disconnected
        }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.setValue(String(origin.url.absoluteString.dropLast()), forHTTPHeaderField: "Origin")
        request.httpShouldHandleCookies = false
        if authenticated {
            guard let cookie = cookie else { throw CompanionError.sessionExpired }
            request.setValue(cookie, forHTTPHeaderField: "Cookie")
            request.setValue("application/json", forHTTPHeaderField: "Accept")
        }
        if let body = body {
            request.httpMethod = "POST"
            request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
            request.httpBody = body
        }
        let (data, response) = try await session.data(for: request)
        guard !closed, !Task.isCancelled else { throw CompanionError.disconnected }
        guard let http = response as? HTTPURLResponse, origin.permits(http.url),
              http.url?.path == path, data.count <= 8_388_608 else { throw CompanionError.invalidResponse }
        if http.statusCode == 401 {
            cookie = nil
            throw CompanionError.sessionExpired
        }
        return (data, http)
    }

    func probe() async throws {
        let (_, response) = try await send("/pair")
        guard response.statusCode == 200, response.mimeType == "text/html",
              response.value(forHTTPHeaderField: "Set-Cookie") == nil else {
            throw CompanionError.invalidResponse
        }
    }

    // The server issues a 32-byte URL-safe random token and a narrowly scoped
    // Secure/HttpOnly/SameSite=Strict session cookie. Keep that exact token
    // only in RAM; never use the shared cookie jar or follow the 303.
    static func pairingCookie(_ header: String) -> String? {
        let parts = header.split(separator: ";", omittingEmptySubsequences: false)
            .map { $0.trimmingCharacters(in: .whitespaces) }
        guard parts.count == 5,
              let first = parts.first, first.hasPrefix("bridge_session=") else { return nil }
        let token = String(first.dropFirst("bridge_session=".count))
        guard token.range(of: "^[A-Za-z0-9_-]{43}$", options: .regularExpression) != nil,
              Set(parts.dropFirst().map { $0.lowercased() }) ==
              Set(["secure", "httponly", "samesite=strict", "path=/"]) else { return nil }
        return first
    }

    func pair(code: String) async throws {
        guard !closed, cookie == nil else { throw CompanionError.disconnected }
        let value = code.trimmingCharacters(in: .whitespacesAndNewlines)
        guard value.range(of: "^[A-Za-z0-9_-]{1,128}$", options: .regularExpression) != nil else {
            throw CompanionError.rejectedCode
        }
        // All accepted characters are form-safe; no user code in URLs or logs.
        let (body, response) = try await send("/pair", body: Data(("code=" + value).utf8))
        if response.statusCode == 403 { throw CompanionError.rejectedCode }
        guard response.statusCode == 303, body.isEmpty, response.value(forHTTPHeaderField: "Location") == "/",
              let header = response.value(forHTTPHeaderField: "Set-Cookie"),
              let issued = Self.pairingCookie(header) else { throw CompanionError.invalidResponse }
        cookie = issued
    }

    private func json<T: Decodable>(_ path: String, as: T.Type) async throws -> T {
        let (data, response) = try await send(path, authenticated: true)
        if response.statusCode == 404 { throw CompanionError.unauthorizedScope }
        guard response.statusCode == 200, response.mimeType == "application/json",
              response.value(forHTTPHeaderField: "Location") == nil,
              response.value(forHTTPHeaderField: "Set-Cookie") == nil else {
            throw CompanionError.invalidResponse
        }
        do { return try JSONDecoder().decode(T.self, from: data) }
        catch { throw CompanionError.invalidResponse }
    }

    static func validProject(_ id: String) -> Bool {
        id.range(of: "^[0-9a-f]{12}$", options: .regularExpression) != nil
    }

    static func validTask(_ id: String) -> Bool {
        id.range(of: "^T[0-9]{4,}$", options: .regularExpression) != nil
    }

    static func validWorkflow(_ id: String) -> Bool {
        validTask(id) || id.range(of: "^W[0-9]{4,}$", options: .regularExpression) != nil
    }

    static func validateOverview(_ data: Overview) throws {
        let projects = Set(data.projects.map(\.pid))
        guard !data.actions, data.accounts.isEmpty, data.switches.isEmpty,
              projects.count == data.projects.count, projects.allSatisfy({ validProject($0) }),
              data.tasks.allSatisfy({ projects.contains($0.pid) && validTask($0.task_id) }),
              data.attention.allSatisfy({ projects.contains($0.pid) && validTask($0.task_id) }),
              data.running.allSatisfy({ projects.contains($0.pid) && validTask($0.task_id) }),
              data.requests.allSatisfy({ projects.contains($0.pid) && validWorkflow($0.id) }) else {
            throw CompanionError.invalidResponse
        }
    }

    func overview() async throws -> Overview {
        let data = try await json("/api/overview", as: Overview.self)
        try Self.validateOverview(data)
        return data
    }

    func task(project: String, id: String) async throws -> TaskEvidence {
        guard Self.validProject(project), Self.validTask(id) else { throw CompanionError.unauthorizedScope }
        let data = try await json("/api/projects/\(project)/tasks/\(id)", as: TaskEvidence.self)
        guard data.task_id == id else { throw CompanionError.invalidResponse }
        return data
    }

    func workflow(project: String, id: String) async throws -> WorkflowDetail {
        guard Self.validProject(project),
              Self.validWorkflow(id) else {
            throw CompanionError.unauthorizedScope
        }
        let data = try await json("/api/projects/\(project)/requests/\(id)", as: WorkflowDetail.self)
        guard data.pid == project, data.id == id, data.tasks.allSatisfy({ Self.validTask($0.task_id) }),
              Set(data.tasks.map(\.task_id)).count == data.tasks.count else { throw CompanionError.invalidResponse }
        return data
    }
}

import UIKit
import SwiftUI
import Combine

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.rootViewController = UIHostingController(rootView: CompanionRoot(model: CompanionModel()))
        window.makeKeyAndVisible()
        self.window = window
        return true
    }
}

@MainActor
final class CompanionModel: ObservableObject {
    enum Phase { case setup, checking, pairing, redeeming, connected }
    @Published private(set) var phase: Phase = .setup
    @Published private(set) var overview: Overview?
    @Published private(set) var lastReceived: Date?
    @Published private(set) var overviewRevision = UUID()
    @Published private(set) var stale = true
    @Published private(set) var refreshing = false
    @Published private(set) var originText = ""
    @Published private(set) var message: String?
    private var client: CompanionClient?
    private var epoch = UUID()
    private var foreground = true

    var freshness: String {
        if let received = lastReceived {
            let time = received.formatted(date: .omitted, time: .shortened)
            return stale ? "Disconnected or stale · last received \(time)" : "Received \(time) · Read only"
        }
        return stale ? "No verified connection data" : "Connecting"
    }

    private func current(_ candidate: CompanionClient, _ request: UUID) -> Bool {
        foreground && client === candidate && request == epoch
    }

    private func display(_ error: Error) -> String {
        if let issue = error as? CompanionError { return issue.localizedDescription }
        // Do not expose raw network errors that might include a URL or credential.
        return "Connection failed. Check the host address, network and trusted TLS certificate."
    }

    func disconnect(_ reason: String? = nil) {
        epoch = UUID()
        client?.close()
        client = nil
        overview = nil
        overviewRevision = UUID()
        lastReceived = nil
        stale = true
        refreshing = false
        phase = .setup
        message = reason
    }

    func connect(_ text: String) async {
        guard phase == .setup, foreground else { return }
        message = nil
        originText = text
        let origin: Origin
        do { origin = try Origin(text) }
        catch {
            message = "Enter an HTTPS origin only, without a path, query or code."
            return
        }
        originText = origin.url.absoluteString
        let candidate = CompanionClient(origin: origin)
        client = candidate
        let request = epoch
        phase = .checking
        do {
            try await candidate.probe()
            guard current(candidate, request) else { return }
            phase = .pairing
        } catch {
            guard current(candidate, request) else { return }
            disconnect(display(error))
        }
    }

    func pair(_ code: String) async {
        guard phase == .pairing, let candidate = client, foreground else { return }
        let request = epoch
        message = nil
        phase = .redeeming
        do {
            try await candidate.pair(code: code)
            guard current(candidate, request) else { return }
            phase = .connected
            await refresh()
        } catch {
            guard current(candidate, request) else { return }
            if let issue = error as? CompanionError, case .rejectedCode = issue {
                message = display(error)
                phase = .pairing
            } else {
                // Outcome may be unknown; never automatically replay the one-use POST.
                disconnect("Pairing could not be confirmed. Restart the companion host for a fresh code.")
            }
        }
    }

    private func sessionFailure(_ error: Error) {
        if let issue = error as? CompanionError, case .sessionExpired = issue {
            disconnect(display(error))
        } else {
            stale = true
            message = display(error)
        }
    }

    func refresh() async {
        guard phase == .connected, foreground, !refreshing, let candidate = client else { return }
        refreshing = true
        let request = epoch
        do {
            let data = try await candidate.overview()
            guard current(candidate, request) else { return }
            overviewRevision = UUID()
            overview = data
            lastReceived = Date()
            stale = false
            message = nil
            refreshing = false
        } catch {
            guard current(candidate, request) else { return }
            refreshing = false
            sessionFailure(error)
        }
    }

    func task(_ pid: String, _ id: String, workflowID: String? = nil) async throws -> TaskEvidence {
        guard phase == .connected, foreground, let candidate = client,
              let snapshot = overview, snapshot.project(pid) != nil else { throw CompanionError.unauthorizedScope }
        let request = epoch, revision = overviewRevision
        do {
            if !snapshot.containsTask(pid, id) {
                guard let workflowID = workflowID, snapshot.containsWorkflow(pid, workflowID) else {
                    throw CompanionError.unauthorizedScope
                }
                let workflow = try await candidate.workflow(project: pid, id: workflowID)
                guard workflow.tasks.contains(where: { $0.task_id == id }) else { throw CompanionError.unauthorizedScope }
            }
            guard current(candidate, request), revision == overviewRevision, !Task.isCancelled else { throw CancellationError() }
            let evidence = try await candidate.task(project: pid, id: id)
            guard current(candidate, request), revision == overviewRevision, !Task.isCancelled else { throw CancellationError() }
            return evidence
        } catch {
            if Task.isCancelled || error is CancellationError || !current(candidate, request) { throw CancellationError() }
            // A scoped 404 is not a disconnected session. Keep it distinct.
            if let issue = error as? CompanionError, case .unauthorizedScope = issue { throw issue }
            sessionFailure(error)
            throw error
        }
    }

    func workflow(_ pid: String, _ id: String) async throws -> WorkflowDetail {
        guard phase == .connected, foreground, let candidate = client,
              let snapshot = overview, snapshot.project(pid) != nil,
              snapshot.containsWorkflow(pid, id) else { throw CompanionError.unauthorizedScope }
        let request = epoch, revision = overviewRevision
        do {
            let record = try await candidate.workflow(project: pid, id: id)
            guard current(candidate, request), revision == overviewRevision, !Task.isCancelled else { throw CancellationError() }
            return record
        } catch {
            if Task.isCancelled || error is CancellationError || !current(candidate, request) { throw CancellationError() }
            if let issue = error as? CompanionError, case .unauthorizedScope = issue { throw issue }
            sessionFailure(error)
            throw error
        }
    }

    func projectLabel(_ project: Project) -> String {
        let duplicate = (overview?.projects ?? []).filter { $0.name == project.name }.count > 1
        let branch = project.branch.map { " · " + $0 } ?? ""
        return project.name + branch + (duplicate ? " · " + project.pid : "")
    }

    func taskLabel(_ project: Project, _ taskID: String) -> String {
        let duplicate = (overview?.projects ?? []).filter { $0.name == project.name }.count > 1
        return project.name + " · " + taskID + (project.branch.map { " · " + $0 } ?? "") + (duplicate ? " · " + project.pid : "")
    }

    func suspend() {
        foreground = false
        if phase == .checking || phase == .redeeming {
            disconnect("Connection interrupted. Restart the companion host if a pairing code was submitted.")
            return
        }
        stale = true
        refreshing = false
        epoch = UUID()
        client?.cancelRequests()
    }

    func resume() {
        foreground = true
        Task { await refresh() }
    }
}

private func statusTitle(_ value: String, reason: String? = nil) -> String {
    let names: [String: String] = [
        "review_wait": "Waiting for review", "blocked": "Blocked", "runner_dead": "Runner stopped",
        "failed": "Failed", "paused": "Paused", "rework_wait": "Waiting for resume",
        "needs": "Needs approval", "REVIEW": "Waiting for review", "READY": "Ready",
        "RUNNING": "Running", "VERIFYING": "Verifying", "BLOCKED": "Blocked",
        "APPROVED": "Approved", "DONE": "Done", "CANCELLED": "Cancelled", "FAILED": "Failed",
        "PAUSED": "Paused", "REWORK": "Rework", "BACKLOG": "Backlog",
        "queue": "Queued", "build": "Building", "check": "Verifying", "review": "Review", "done": "Done"
    ]
    let label = names[value] ?? value.replacingOccurrences(of: "_", with: " ").capitalized
    return reason.map { "\(label) · \($0.replacingOccurrences(of: "_", with: " ").lowercased())" } ?? label
}

private struct StateLabel: View {
    let value: String
    var reason: String? = nil
    private var critical: Bool { ["BLOCKED", "FAILED", "blocked", "failed", "runner_dead"].contains(value) }
    var body: some View {
        Label(statusTitle(value, reason: reason), systemImage: critical ? "exclamationmark.circle.fill" : "circle.fill")
            .font(.caption.weight(.semibold))
            .foregroundColor(critical ? .red : .secondary)
            .accessibilityLabel(statusTitle(value, reason: reason))
    }
}

@MainActor
struct CompanionRoot: View {
    @ObservedObject var model: CompanionModel
    private let timer = Timer.publish(every: 12, on: .main, in: .common).autoconnect()
    var body: some View {
        Group {
            if model.phase == .connected {
                CompanionTabs(model: model)
            } else {
                SetupView(model: model)
            }
        }
        .onReceive(timer) { _ in Task { await model.refresh() } }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.didEnterBackgroundNotification)) { _ in
            model.suspend()
        }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.willEnterForegroundNotification)) { _ in
            model.resume()
        }
    }
}

@MainActor
private struct SetupView: View {
    @ObservedObject var model: CompanionModel
    @State private var origin = ""
    @State private var code = ""
    private var askingCode: Bool { model.phase == .pairing || model.phase == .redeeming }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Image(systemName: "point.3.connected.trianglepath.dotted")
                    .font(.title.bold()).accessibilityHidden(true)
                Text("AOK Companion").font(.largeTitle.bold())
                Text("See where your agents need you. Decisions and execution stay on your trusted host.")
                    .foregroundColor(.secondary)
                Divider()
                if askingCode {
                    Text("Pair with your host").font(.title2.bold())
                    Text(model.originText).font(.subheadline.monospaced()).foregroundColor(.secondary)
                    Text("One-time pairing code").font(.subheadline.weight(.medium))
                    SecureField("Enter code printed on the host", text: $code)
                        .textContentType(.oneTimeCode).autocapitalization(.none).disableAutocorrection(true)
                        .padding(14).background(Color(uiColor: .secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12))
                        .accessibilityIdentifier("pair-code")
                    Button {
                        let value = code
                        code = ""
                        Task { await model.pair(value) }
                    } label: {
                        Text(model.phase == .redeeming ? "Pairing…" : "Pair").frame(maxWidth: .infinity)
                    }.buttonStyle(.borderedProminent).controlSize(.large)
                        .disabled(model.phase == .redeeming || code.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    Button("Change host") { code = ""; model.disconnect() }
                        .disabled(model.phase == .redeeming)
                } else {
                    Text("Connect to a host").font(.title2.bold())
                    Text("HTTPS origin").font(.subheadline.weight(.medium))
                    TextField("https://host.example:8766", text: $origin)
                        .keyboardType(.URL).autocapitalization(.none).disableAutocorrection(true)
                        .padding(14).background(Color(uiColor: .secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12))
                        .accessibilityIdentifier("host-origin")
                    Button {
                        Task { await model.connect(origin) }
                    } label: {
                        Text(model.phase == .checking ? "Checking host…" : "Connect").frame(maxWidth: .infinity)
                    }.buttonStyle(.borderedProminent).controlSize(.large)
                        .disabled(model.phase == .checking || origin.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
                if let message = model.message {
                    Label(message, systemImage: "exclamationmark.circle").foregroundColor(.red)
                        .font(.subheadline).accessibilityIdentifier("connection-message")
                }
                Label("Read only. Connect only to a host you control. Your device verifies its TLS certificate.",
                      systemImage: "lock.shield").font(.footnote).foregroundColor(.secondary)
            }
            .padding(24).frame(maxWidth: 500).frame(maxWidth: .infinity)
        }.onAppear { origin = model.originText }
    }
}

@MainActor
private struct CompanionTabs: View {
    @ObservedObject var model: CompanionModel
    var body: some View {
        TabView {
            NavigationView {
                AttentionView(model: model)
                Text("Select a task to inspect").foregroundColor(.secondary)
            }.tabItem { Label("Attention", systemImage: "tray") }
            NavigationView {
                ProjectsView(model: model)
                Text("Select a project").foregroundColor(.secondary)
            }.tabItem { Label("Projects", systemImage: "folder") }
            NavigationView {
                ConnectionView(model: model)
            }.tabItem { Label("Connection", systemImage: "link") }
        }
    }
}

@MainActor
private struct ConnectionStatus: View {
    @ObservedObject var model: CompanionModel
    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Label(model.freshness, systemImage: model.stale ? "exclamationmark.circle" : "lock.shield")
                .font(.caption.weight(.medium)).foregroundColor(model.stale ? .orange : .secondary)
                .accessibilityIdentifier("connection-freshness")
            if let message = model.message { Text(message).font(.footnote).foregroundColor(.secondary) }
        }
    }
}

private struct TaskRow: View {
    let title: String
    let identity: String
    let status: String
    var reason: String? = nil
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.body.weight(.semibold))
            Text(identity).font(.caption).foregroundColor(.secondary)
            StateLabel(value: status, reason: reason)
        }.padding(.vertical, 7)
    }
}

@MainActor
private struct AttentionView: View {
    @ObservedObject var model: CompanionModel
    @State private var selectedProject = ""
    var body: some View {
        List {
            Section {
                ConnectionStatus(model: model)
                if let overview = model.overview {
                    Text("\(overview.running.count) active · \(overview.projects.count) projects")
                        .font(.subheadline).foregroundColor(.secondary)
                    if overview.projects.count > 1 {
                        Picker("Scope", selection: $selectedProject) {
                            Text("All projects").tag("")
                            ForEach(overview.projects) { project in Text(model.projectLabel(project)).tag(project.pid) }
                        }.pickerStyle(.menu)
                    }
                } else if model.refreshing { ProgressView("Loading workspace") }
            }
            if let overview = model.overview {
                Section("Needs your attention") {
                    let items = overview.attention.filter { selectedProject.isEmpty || $0.pid == selectedProject }
                    if items.isEmpty {
                        Text(model.stale ? "Attention data may be stale." : "No tasks need attention in this scope.")
                            .foregroundColor(.secondary)
                    }
                    ForEach(items) { item in
                        if let project = overview.project(item.pid) {
                            NavigationLink(destination: EvidenceView(model: model, project: project, taskID: item.task_id)) {
                                TaskRow(title: item.objective, identity: model.taskLabel(project, item.task_id), status: item.kind, reason: item.reason)
                            }.accessibilityIdentifier("task-\(item.id)")
                        }
                    }
                }
            }
        }.listStyle(.plain).navigationTitle("Attention")
            .refreshable { await model.refresh() }
            .toolbar { ToolbarItem(placement: .navigationBarTrailing) {
                Button { Task { await model.refresh() } } label: { Image(systemName: "arrow.clockwise") }
                    .accessibilityLabel("Refresh").disabled(model.refreshing)
            } }
    }
}

@MainActor
private struct ProjectsView: View {
    @ObservedObject var model: CompanionModel
    var body: some View {
        List {
            ConnectionStatus(model: model)
            if let overview = model.overview {
                ForEach(overview.projects) { project in
                    NavigationLink(destination: ProjectView(model: model, project: project)) {
                        VStack(alignment: .leading, spacing: 5) {
                            Text(model.projectLabel(project)).font(.body.weight(.semibold))
                            Text(project.root).font(.caption).foregroundColor(.secondary)
                            if project.root_missing || project.error != nil {
                                Label("Checkout unavailable", systemImage: "exclamationmark.triangle").font(.caption).foregroundColor(.orange)
                            }
                        }.padding(.vertical, 5)
                    }.accessibilityIdentifier("project-\(project.pid)")
                }
                if overview.projects.isEmpty { Text("No projects in this session.").foregroundColor(.secondary) }
            } else if model.refreshing { ProgressView("Loading projects") }
        }.listStyle(.plain).navigationTitle("Projects").refreshable { await model.refresh() }
    }
}

@MainActor
private struct ProjectView: View {
    @ObservedObject var model: CompanionModel
    let project: Project
    var body: some View {
        List {
            ConnectionStatus(model: model)
            Section("Checkout") {
                if let current = model.overview?.project(project.pid) {
                    Text(current.root).font(.footnote.monospaced())
                    Text(current.branch ?? "Branch unknown").foregroundColor(.secondary)
                } else { Text("Checkout no longer in this session.").foregroundColor(.orange) }
            }
            Section("Workflows") {
                ForEach((model.overview?.requests ?? []).filter { $0.pid == project.pid && $0.id.hasPrefix("W") }) { request in
                    NavigationLink(destination: WorkflowView(model: model, project: project, workflow: request)) {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(request.name)
                            Text("\(request.id) · \(request.done) of \(request.total) done").font(.caption).foregroundColor(.secondary)
                        }
                    }
                }
            }
            Section("Tasks") {
                let tasks = (model.overview?.tasks ?? []).filter { $0.pid == project.pid }
                if tasks.isEmpty { Text("No tasks recorded in this view.").foregroundColor(.secondary) }
                ForEach(tasks) { item in
                    NavigationLink(destination: EvidenceView(model: model, project: project, taskID: item.task_id)) {
                        TaskRow(title: item.objective, identity: item.task_id, status: item.exception ?? item.state, reason: item.reason)
                    }.accessibilityIdentifier("task-\(item.id)")
                }
            }
        }.listStyle(.plain).navigationTitle(project.name).navigationBarTitleDisplayMode(.inline)
            .refreshable { await model.refresh() }
    }
}

@MainActor
private struct ConnectionView: View {
    @ObservedObject var model: CompanionModel
    var body: some View {
        List {
            Section("Connection") {
                ConnectionStatus(model: model)
                Text(model.originText).font(.footnote.monospaced())
                Button("Refresh workspace") { Task { await model.refresh() } }.disabled(model.refreshing)
            }
            Section("Access") {
                Label("Read-only workspace", systemImage: "lock.shield")
                Text("Execute, approve, manage providers and inspect logs on the authorized host.")
                    .font(.subheadline).foregroundColor(.secondary)
                Text("Disconnect clears this session locally. Stop the companion process on the host to revoke access.")
                    .font(.footnote).foregroundColor(.secondary)
            }
            Button("Disconnect", role: .destructive) { model.disconnect() }
        }.listStyle(.plain).navigationTitle("Connection")
    }
}

@MainActor
private struct EvidenceView: View {
    @ObservedObject var model: CompanionModel
    let project: Project
    let taskID: String
    var workflowID: String? = nil
    @State private var evidence: TaskEvidence?
    @State private var failure: String?
    @State private var observed: Date?
    @State private var loading = false
    @State private var observedRevision: UUID?
    @State private var detailRequest = UUID()

    private func load() async {
        let request = UUID(), revision = model.overviewRevision
        detailRequest = request
        loading = true
        failure = nil
        defer { if detailRequest == request { loading = false } }
        do {
            let value = try await model.task(project.pid, taskID, workflowID: workflowID)
            guard !Task.isCancelled, detailRequest == request, revision == model.overviewRevision else { return }
            evidence = value
            observed = Date()
            observedRevision = revision
        } catch {
            guard !Task.isCancelled, detailRequest == request else { return }
            if error is CancellationError { return }
            if let issue = error as? CompanionError, case .unauthorizedScope = issue {
                evidence = nil
                observed = nil
                observedRevision = nil
                failure = "This task is no longer in the observed workspace scope."
            } else {
                observedRevision = nil
                failure = "Unable to refresh task evidence. Retained evidence is stale."
            }
        }
    }

    var body: some View {
        List {
            Section {
                ConnectionStatus(model: model)
                if let observed = observed {
                    Text((model.stale || observedRevision != model.overviewRevision ? "Stale evidence snapshot · received " : "Recorded evidence snapshot · received ") + observed.formatted(date: .omitted, time: .shortened))
                        .font(.caption).foregroundColor(model.stale || observedRevision != model.overviewRevision ? .orange : .secondary)
                }
                if let failure = failure { Label(failure, systemImage: "exclamationmark.circle").foregroundColor(.orange) }
                if let currentProject = model.overview?.project(project.pid) {
                    Text(model.taskLabel(currentProject, taskID)).font(.caption.monospaced()).foregroundColor(.secondary)
                    Text(currentProject.root).font(.footnote.monospaced())
                    Text(currentProject.branch ?? "Branch unknown").font(.caption).foregroundColor(.secondary)
                } else {
                    Text("Checkout is no longer in this session.").foregroundColor(.orange)
                }
            }
            if let evidence = evidence, let snapshot = model.overview, snapshot.project(project.pid) != nil,
               snapshot.containsTask(project.pid, taskID) || workflowID.map({ snapshot.containsWorkflow(project.pid, $0) }) == true {
                if let current = model.overview?.tasks.first(where: { $0.pid == project.pid && $0.task_id == taskID }), current.state != evidence.state {
                    Text("Task state changed. Refresh evidence before relying on this snapshot.").font(.footnote).foregroundColor(.orange)
                }
                Section {
                    Text(evidence.objective).font(.title2.bold())
                    StateLabel(value: evidence.exception ?? evidence.state)
                    if let risk = evidence.risk_level { Text("Risk: \(risk.capitalized)").font(.caption) }
                }
                Section("Scope violations") {
                    if evidence.scope_violations.isEmpty { Text("No recorded scope violations").foregroundColor(.secondary) }
                    else {
                        ForEach(Array(evidence.scope_violations.enumerated()), id: \.offset) { _, item in
                            Label(item, systemImage: "exclamationmark.triangle.fill").foregroundColor(.red)
                        }
                    }
                    if let failure = evidence.failure, !failure.isEmpty {
                        DisclosureGroup("Diagnosis") { Text(failure).font(.footnote.monospaced()) }
                    }
                }
                Section("Verification checks") {
                    if evidence.checks.isEmpty {
                        Text("No verification checks recorded. Quality is not verified.").foregroundColor(.secondary)
                    } else {
                        Text("\(evidence.checks.filter { $0.passed == true }.count) of \(evidence.checks.count) recorded checks passed")
                            .font(.subheadline.weight(.semibold))
                        ForEach(Array(evidence.checks.enumerated()), id: \.offset) { _, check in
                            VStack(alignment: .leading, spacing: 5) {
                                Label(check.passed == true ? "Passed" : check.passed == false ? "Failed" : "Unknown",
                                      systemImage: check.passed == true ? "checkmark.circle" : "exclamationmark.circle")
                                    .foregroundColor(check.passed == true ? .green : check.passed == false ? .red : .secondary)
                                Text(check.command).font(.footnote.monospaced())
                                if !check.error.isEmpty { Text(check.error).font(.caption).foregroundColor(.secondary) }
                            }
                        }
                    }
                    if evidence.scope_assurance == "SNAPSHOT_ONLY" {
                        Text("Snapshot only; no proof against concurrent edits to the same file.")
                            .font(.footnote).foregroundColor(.secondary)
                    }
                }
                Section("Changed files") {
                    if evidence.files.isEmpty { Text("None recorded").foregroundColor(.secondary) }
                    ForEach(Array(evidence.files.enumerated()), id: \.offset) { _, file in Text(file).font(.footnote.monospaced()) }
                }
                Section("Agent report · not independent evidence") {
                    if evidence.final.isEmpty { Text("No agent report recorded").foregroundColor(.secondary) }
                    else { AgentReportView(raw: evidence.final) }
                }
                Section("Recorded reviews") {
                    if evidence.reviews.isEmpty { Text("None recorded").foregroundColor(.secondary) }
                    ForEach(Array(evidence.reviews.enumerated()), id: \.offset) { _, review in
                        VStack(alignment: .leading, spacing: 5) {
                            Text(review.decision ?? "Unknown").font(.subheadline.weight(.medium))
                            if let actor = review.actor { Text(actor).font(.caption).foregroundColor(.secondary) }
                            if !review.notes.isEmpty { Text(review.notes) }
                        }
                    }
                }
                Section("Attempts") {
                    if evidence.attempts.isEmpty { Text("None recorded").foregroundColor(.secondary) }
                    ForEach(Array(evidence.attempts.enumerated()), id: \.offset) { _, attempt in
                        Text("Attempt \(attempt.n) · \(attempt.outcome ?? "Unknown")")
                    }
                }
                if let command = evidence.safeResultCommand, observedRevision == model.overviewRevision, !model.stale {
                    Section("View recorded result on host") {
                        Text("Use the exact checkout above on the authorized host. This companion cannot execute commands.").font(.footnote)
                        Text(command).font(.footnote.monospaced()).textSelection(.enabled)
                    }
                }
            } else if loading { ProgressView("Loading task evidence") }
        }.listStyle(.plain).navigationTitle("Evidence").navigationBarTitleDisplayMode(.inline)
            .task(id: model.overviewRevision) { await load() }
            .refreshable { await load() }
    }
}


private struct AgentReportView: View {
    let raw: String
    private var report: [String: Any]? {
        guard let data = raw.data(using: .utf8) else { return nil }
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
    }
    var body: some View {
        if let data = report {
            if let summary = data["summary"] as? String, !summary.isEmpty { Text(summary) }
            if let status = data["status"] as? String, !status.isEmpty {
                Text("Agent-reported status: " + status).font(.subheadline.weight(.medium))
            }
            if let notes = data["notes"] as? String, !notes.isEmpty { Text(notes).font(.subheadline) }
            DisclosureGroup("Raw agent output") { Text(raw).font(.footnote.monospaced()).textSelection(.enabled) }
        } else {
            Text(raw).font(.footnote).textSelection(.enabled)
        }
    }
}

@MainActor
private struct WorkflowView: View {
    @ObservedObject var model: CompanionModel
    let project: Project
    let workflow: Workflow
    @State private var detail: WorkflowDetail?
    @State private var failed = false
    @State private var loading = false
    @State private var revision: UUID?
    @State private var requestID = UUID()
    private func load() async {
        let request = UUID(), expectedRevision = model.overviewRevision
        requestID = request
        loading = true
        failed = false
        defer { if requestID == request { loading = false } }
        do {
            let value = try await model.workflow(project.pid, workflow.id)
            guard !Task.isCancelled, requestID == request, expectedRevision == model.overviewRevision else { return }
            detail = value
            revision = expectedRevision
        } catch {
            guard !Task.isCancelled, requestID == request, !(error is CancellationError) else { return }
            revision = nil
            if let issue = error as? CompanionError, case .unauthorizedScope = issue { detail = nil }
            failed = true
        }
    }
    var body: some View {
        List {
            ConnectionStatus(model: model)
            Section(workflow.id) {
                Text(workflow.name).font(.title2.bold())
                Text("\(detail?.done ?? workflow.done) of \(detail?.total ?? workflow.total) recorded steps done")
            }
            if let detail = detail, model.overview?.containsWorkflow(project.pid, workflow.id) == true {
                if model.stale || revision != model.overviewRevision {
                    Text("Workflow steps are stale; refreshing.").font(.caption).foregroundColor(.orange)
                }
                Section("Steps") {
                    ForEach(detail.tasks, id: \.task_id) { step in
                        NavigationLink(destination: EvidenceView(model: model, project: project, taskID: step.task_id, workflowID: workflow.id)) {
                            TaskRow(title: step.objective, identity: step.task_id, status: step.exception ?? step.stage ?? "Unknown")
                        }
                    }
                }
            } else if loading { ProgressView("Loading steps") }
            if failed { Text("Cannot load workflow steps.").foregroundColor(.secondary) }
        }.listStyle(.plain).navigationTitle("Workflow").navigationBarTitleDisplayMode(.inline)
            .task(id: model.overviewRevision) { await load() }.refreshable { await load() }
    }
}

# Install and operate Agent Orchestration Kit

One local Python runtime owns workflow state, Git scope, provider subprocesses, authorization,
verification and recovery. CLI, TUI, Web, optional Desktop, stdio MCP, host adapters and the Python SDK share that
runtime. No separate Go runtime or browser-only execution engine is required. The comparative
Go workload is a research artifact, not a production dependency.

## Platform capabilities

| Surface | macOS / Linux execution host | Native Windows | Windows with WSL2 | Browser with a local host | Standalone browser |
| --- | --- | --- | --- | --- | --- |
| Portable wheel / CLI setup | Supported; verify using doctor | Supported for observer mode | Install the Linux wheel inside WSL2 | Host CLI performs setup | No host installer |
| TUI, task/history inspection | Local | Observer | In Linux terminal | Web dashboard instead | Requires host |
| Web task actions | Authorized actions on host | Read only | Browser controls WSL localhost host | Delegates to local host | Cannot execute locally |
| Optional native Desktop window | Local dashboard with supported renderer; verify native setup | Observer only, renderer required | Use Web from Windows host; WSL GUI not certified | No native renderer in browser | Not supported |
| MCP stdio / Python SDK | Local, same service gates | Read only | Run MCP and SDK in WSL2 | Not a native process transport | Requires a backend |
| Skills / Agents / Plugins | Project-bound exports; actual host discovery requires pilot | Export supported; execution blocked | Export in WSL project | No native install | No native install |
| AI provider login and execution | Native CLIs and authentication prerequisites | Blocked by platform policy | Native Linux CLIs inside distro; verify on actual WSL2 | Host only | Requires authenticated backend |
| Verify / process recovery | Supported only when matching host capabilities are available | Blocked; process-tree and FS sandbox parity not established | Linux kernel and confinement must be verified | Host only | Requires backend |

A capability is a preflight or implementation description, not a claim of verification across every
provider/host. See [architecture audit](artifacts/platform-capability.md) and
[implementation evidence](artifacts/platform-implementation.md). Current exact-snapshot status:
[release capability matrix](artifacts/go-live-readiness/README.md). The final PR #99 CI verified all eleven jobs: macOS/Linux core, Windows observer, three native QC desktop distributions, runtime packages and installed Android/iOS simulator journeys. Public signing, physical LAN, native live-provider execution and owner visual acceptance remain unverified.

## 1. Install

Use Git and [uv](https://docs.astral.sh/uv/); uv manages Python 3.12+. Install the package from an
audited Git reference or a verified wheel, without cloning an editable checkout into the runtime:

```sh
uv tool install "git+https://github.com/leetuanbmt/agent-orchestration-kit.git@<audited-ref>"
uv tool update-shell
aok doctor
```

For development, `uv sync --locked` in the kit checkout and `uv run aok ...`.
For local E2E, use a disposable checkout under the repository's ignored `.workspace/`; keep
implementation/commits and test execution separate when using a local QC-only machine.
See [local E2E runbook](qa/local-e2e.md).
For a built wheel, `uv tool install /path/to/agent_orchestration_kit-0.1.0-py3-none-any.whl`.
Only install official provider CLIs you intend to use; authenticate using the provider's own
supported login flow on the execution host. The kit never needs a key pasted into project config.

### macOS / Linux

In the Git project:

```sh
aok init
aok config-check
aok health
aok
aok web --open
```

`doctor` is project-independent; `health` checks the project's configuration and provider
prerequisites. Default verification refuses to run if confinement cannot be established.
Strict Linux TCP confinement requires Landlock ABI 4+. macOS Seatbelt is best effort; provider
sandbox behavior and credential protection must be tested with the actual CLI version.

### Windows

Native PowerShell can install the package with the same uv commands, run `doctor`,
project setup/configuration, inspect local stored tasks and use the read-only dashboard.
No task execution, approval, provider login via the bridge, unsafe credential storage,
or agent recovery is enabled on native Windows. A Windows Job Object alone would not supply
filesystem confinement.

For actual AI work, use WSL2 as a distinct Linux execution environment:

```powershell
wsl --install -d Ubuntu
wsl --list --verbose
```

Complete the distro setup interactively, then install Git, uv, the kit and the provider CLIs
**inside that distro**. Keep the repository, state database and account homes on its Linux
filesystem, rather than sharing live SQLite files or authentication homes across operating
systems. Run the same Linux commands and open the one-time URL in a Windows browser using
the distro's local forwarding. WSL2 runtime verification remains dependent on its actual
kernel, network topology, provider CLIs and user authentication.

## 2. Integration surfaces

- CLI: `aok doctor`, `init`, `create`, `execute`, `list`, `result`, recovery
  through the existing workflow/restart path, and other documented commands on an execution host.
- MCP: `aok serve` over local stdio. No public anonymous HTTP MCP listener.
- Host packs: `aok integrations list`, then export a new workspace or plugin pack into
  a staging directory. Claude Code, Codex, Antigravity, OpenCode and generic clients have explicit
  export formats; native host installation is a distinct pilot.
- Python SDK: `from bridge.sdk import BridgeClient, TaskSpec`. Use an async context and one owning
  client per project; SDK calls the same service. Human approvals remain human-only.
- Browser: `aok web` is a loopback-only UI. It can display registered project evidence and
  submit allowlisted actions to its local host when permitted. It cannot start arbitrary terminal
  commands, access arbitrary filesystem content, or authenticate a native AI provider as a webpage.

[Host exports, MCP and SDK documentation](integrations.md).

## 3. Update and recover

Finish or stop active runs first. Install a reviewed newer wheel/ref, e.g.
`uv tool install --force "git+https://github.com/leetuanbmt/agent-orchestration-kit.git@<new-audited-ref>"`.
Then run `aok init` in the project to refresh unchanged managed assets; user-owned edits
are preserved or reported as conflicts. This also removes obsolete AOK-owned Claude
`Write(path)` permission rules while retaining canonical `Edit(path)` and owner rules. Do not use `--force` to overwrite an unreviewed conflict.
Interrupted managed-file installation uses a journal and verifies bytes before restoring or finishing;
an independent edit blocks automatic recovery instead of being overwritten. POSIX backups are
restricted to owner permissions; native Windows ACL isolation is not certified.

Use `aok health`, `list`, and `result` after restart. Supported execution hosts recover
interrupted runs according to stored process identities; no guessed PID is killed. A read-only
observer cannot recover or mutate task state. `aok uninstall` removes managed project
files while preserving owner edits. `uv tool uninstall agent-orchestration-kit` removes the installed tool.
Task state/history stays in the configured state store unless explicitly removed by an owner.

## 4. Local Desktop and Hosted Web boundary

`aok desktop` is an optional native window over the existing authenticated loopback dashboard, not a different runner. See [Desktop setup and verification limits](design/desktop.md). It does not make the Web service public or change Windows execution policy.


The current Web server remains on loopback with one-time login/session cookies and allowlisted
actions. A remote public or multi-tenant Web deployment is **not** implemented: it requires an
authenticated host control plane, TLS, per-user/workspace authorization, runner isolation,
credential ownership, audit logging, secure recovery, and a separate threat model. Do not
publish the loopback port to the Internet to approximate desktop access.


### Private HTTPS companion (Web and native mobile client)

`aok companion` shares the existing dashboard over an explicit TLS listener for one
trusted device, on configured projects only. It does not expose execution or approval.
Use a certificate whose SAN matches the host and whose CA is trusted by the client;
keep the key private (owner-only mode on POSIX; restrict its ACL on Windows) and never disable certificate verification. Example:

```sh
aok companion --project /absolute/path/to/worktree \
  --bind 192.168.1.20 --host aok.example.internal --port 8766 \
  --cert /private/certs/aok-chain.pem --key /private/certs/aok-key.pem
```

The default bind is IPv4 loopback. A specific RFC1918 address is allowed for a trusted
private network; wildcard/public IPs are rejected. Use an authenticated private network
where needed; do not port-forward this listener to the public Internet. Open the
printed HTTPS URL on the device and enter the separately printed single-use code.
The code expires after 10 minutes, eight invalid attempts close pairing, and the
session expires after one hour. Stop the host process to revoke the connection.
Restart to pair a new device; do not share the code or redirect terminal output to logs.
Each `--project` must be an existing AOK worktree with task state. The selected
project's tasks, evidence and checkout metadata are visible to the paired owner;
raw attempt logs and account inventory are unavailable. No execution, account
mutation, terminal access, remote human approval, or multi-tenant/team authority.
Native Windows stays observer-only. This private single-device viewer is not the
public hosted service or a cloud runtime. Current Android/iOS native E2E uses localhost,
ADB reverse or simulator TLS. Real private Wi-Fi phone onboarding and iOS Local Network
permission Allow/Deny/recovery remain [separate release gates](artifacts/go-live-readiness/hosted-ci-99/mobile-private-lan-gate.md).

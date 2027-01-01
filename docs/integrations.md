# Integration surfaces

Current host evidence and unresolved native provider gates: [release QC](artifacts/go-live-readiness/README.md).
Claude file permission exports use canonical path-scoped `Edit(...)` for all file-editing
tools. Do not emit `Write(path)` rules; `aok init` removes only retired AOK-owned
entries on upgrade and leaves independent owner rules intact.

The independently installed `aok` CLI is the local execution runtime.
The Web dashboard, MCP server and Python SDK reuse its service and evidence
gates; no provider package or desktop app is required for the CLI itself.
Execution still requires supported provider CLIs, authentication, Git and a
supported local execution host. Native Windows is an observer; use WSL2
for execution. A remote browser alone cannot run provider CLI processes.

## Configure and generate host adapters

Owner-managed `.aok/settings.yaml` is the project settings source. The `runtime` namespace
owns safety/business/verification configuration; the `integrations.hosts` namespace selects
which reviewed adapters are intended, without granting provider permission:

```yaml
version: 1
runtime:
  verify_sandbox: auto
integrations:
  hosts:
    claude: {enabled: true, format: workspace}
    codex: {enabled: true, format: workspace}
    antigravity: {enabled: true, format: workspace}
    opencode: {enabled: false, format: workspace}
    generic: {enabled: false, format: workspace}
```

An explicit host mapping disables omitted hosts. Select exactly one format per host
(workspace or supported plugin); no two active versions of the same skill. Legacy projects
without settings have staging compatibility until migrated. A first `aok init` defaults
to Claude workspace, but choosing only Codex/Agy does not install Claude instructions.
No existing host files are silently overwritten.

```sh
aok integrations list
aok integrations check --project .
aok integrations export claude /tmp/my-project-claude --project .
aok integrations export codex /tmp/my-project-codex --project .
aok integrations export antigravity /tmp/my-project-agy --project .
```

To use another host or plugin format, change its owner-reviewed selection in settings first.
The exporter stages a project-bound skill and host config **outside** the selected repo.
Review the output and merge workspace files manually (one canonical shared skill directory
for Codex/Agy), or install the plugin by the vendor's supported local workflow. Do not
overwrite existing host config or install both formats. The manifest binds each file SHA-256;
the pack contains absolute project paths, so do not publish it. Regenerate if moving a project.

Run `aok integrations check --project .` before and after installation. A workspace conflict
(e.g. stale/duplicate AOK skill, wrong MCP project binding, shadowed managed AGENTS or invalid
settings) is a blocker; the preflight points to the conflicting file. Missing intended
workspace adapter is not proof of readiness. Staged export can be used to prepare a reviewed
repair. A workspace check is static, not native IDE plugin discovery or a global-user
settings audit.

| Host | Workspace export | Plugin export | Native discovery/install verification |
|---|---|---|---|
| Claude Code | `.claude/skills`, `.claude/agents`, `.mcp.json` | `.claude-plugin/plugin.json`, skills, agents, MCP | BLOCKED pending real host |
| Codex | `.agents/skills`, `.codex/agents/*.toml`, `.codex/config.toml` | Agent Plugins 1.0 skills/MCP; workspace custom agent is separate | BLOCKED pending real host |
| Antigravity (agy) | `.agents/skills`, `.agents/agents`, `.agents/mcp_config.json` | Agent Plugins 1.0 skills, agents, MCP | BLOCKED pending real host |
| OpenCode V2 | `.agents/skills`, `.opencode/agents`, `opencode.json` | Not exported | BLOCKED pending real host |
| Other tools | Agent Skills directory and portable stdio MCP configuration for manual import | Not assumed | BLOCKED pending host-specific validation |

The installed canonical skill is copied byte for byte, including its reference
files. Host agents are short pointers to that skill, not copies of the workflow.
There is no hard-coded model. MCP invokes `aok serve` with a fixed
`BRIDGE_PROJECT_ROOT` in the local process environment. Run the CLI health
check, confirm the host actually discovered the skill, agent (where supplied)
and MCP tools, and execute a controlled dogfood task before treating any native
integration as verified.

OpenCode's configuration is the V2 format; V1 needs the documented migration.
Codex's portable plugin manifest does not establish plugin-local custom agent
discovery, so the separate workspace agent is the supported export form.

## MCP and external API

MCP is the external, process-separated API: launch `aok serve` over
stdio in the target environment and use the existing tools and schemas.
The dashboard HTTP interface is a local UI, not a public remote API. Do not
expose it to untrusted networks. No new anonymous execution API is introduced.

For a trusted Python application in the same local execution environment,
use the typed asynchronous SDK. The SDK does not grant account administration
or human approval; those actions retain their existing authorized boundaries.

```python
from bridge.sdk import BridgeClient, TaskSpec, State

async def run(project: str):
    async with BridgeClient(project) as client:
        task = await client.create_task(TaskSpec(
            objective="Fix the isolated calculation",
            allowed_paths=["src/**"],
            acceptance_criteria=["The regression test passes"],
            verification_commands=["python -m pytest tests/test_calc.py"],
        ))
        await client.execute_task(task["task_id"])
        result = await client.task_status(task["task_id"], wait_s=20)
        if result["state"] == State.REVIEW:
            evidence = await client.task_result(task["task_id"])
            return evidence  # Inspect independently before any review decision.
        return result
```

Use one owning SDK client per project per process. Do not run it concurrently
with other CLI/MCP owners for the same project. IDE agents are not constrained by AOK's internal worktree lock if they edit directly. Use one AOK-managed writer and make other host sessions read-only, or use isolated worktrees. It opens its store inside an async
context manager and stops/parks outstanding runs at close. Background execution
and bounded status polling match the MCP interface. If the state is active after
the wait window, continue polling **inside** the open context; a context exit is
not a detached-service launch. Cancelling an awaiting coroutine does not cancel
the underlying task; use `cancel_task` intentionally. Observer clients
(`BridgeClient(project, observer=True)`) skip recovery and prohibit task mutations;
native Windows automatically uses observer mode. This is a service-level
read-only contract, not forensic read-only access to SQLite files. Use the
project's existing CLI for explicitly human-only approval.

## Host documentation

- [Claude Code plugin manifest](https://code.claude.com/docs/en/plugins/manifest-reference) and [subagents](https://code.claude.com/docs/en/sub-agents).
- [Codex plugins](https://developers.openai.com/plugins/build/plugins) and [custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents).
- [Agent Plugins schemas](https://agent-plugins.org/schemas/1.0.0/plugin.schema.json) and [MCP config](https://agent-plugins.org/schemas/1.0.0/mcp.schema.json).
- [Antigravity customization discovery](https://antigravity.google/docs/customization-discovery/), [plugins](https://antigravity.google/docs/build-plugins/) and [MCP](https://antigravity.google/docs/mcp/).
- [OpenCode MCP](https://opencode.ai/docs/mcp-servers/), [migration](https://opencode.ai/docs/migrate-v1/), [agents](https://opencode.ai/docs/agents/) and [skills](https://opencode.ai/docs/skills/).

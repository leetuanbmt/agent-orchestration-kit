# Integration surfaces

The independently installed `agent-bridge` CLI is the local execution runtime.
The Web dashboard, MCP server and Python SDK reuse its service and evidence
gates; no provider package or desktop app is required for the CLI itself.
Execution still requires supported provider CLIs, authentication, Git and a
supported local execution host. Native Windows is an observer; use WSL2
for execution. A remote browser alone cannot run provider CLI processes.

## Generate host adapters

The exporter stages a project-bound skill and host configuration outside the
selected repository; it never overwrites existing directories, modifies host
settings, installs a plugin, or logs in to a provider.

```sh
agent-bridge integrations list
agent-bridge integrations export claude /tmp/my-project-claude --project /path/to/project --format plugin
agent-bridge integrations export codex /tmp/my-project-codex --project /path/to/project
agent-bridge integrations export antigravity /tmp/my-project-agy --project /path/to/project
agent-bridge integrations export opencode /tmp/my-project-opencode --project /path/to/project
agent-bridge integrations export generic /tmp/my-project-generic --project /path/to/project
```

Use existing parent directories and new staging directory names. Review the
generated files and merge workspace files into the intended repo manually
without replacing existing config; alternatively use the host's documented
local-plugin workflow. Do not install both formats for the same project.
The pack includes a SHA-256 manifest for all generated payload files.
Do not publish project-bound packs; they contain the absolute local path.
Regenerate when relocating a project.

| Host | Workspace export | Plugin export | Native discovery/install verification |
|---|---|---|---|
| Claude Code | `.claude/skills`, `.claude/agents`, `.mcp.json` | `.claude-plugin/plugin.json`, skills, agents, MCP | BLOCKED pending real host |
| Codex | `.agents/skills`, `.codex/agents/*.toml`, `.codex/config.toml` | Agent Plugins 1.0 skills/MCP; workspace custom agent is separate | BLOCKED pending real host |
| Antigravity (agy) | `.agents/skills`, `.agents/agents`, `.agents/mcp_config.json` | Agent Plugins 1.0 skills, agents, MCP | BLOCKED pending real host |
| OpenCode V2 | `.agents/skills`, `.opencode/agents`, `opencode.json` | Not exported | BLOCKED pending real host |
| Other tools | Agent Skills directory and portable stdio MCP configuration for manual import | Not assumed | BLOCKED pending host-specific validation |

The installed canonical skill is copied byte for byte, including its reference
files. Host agents are short pointers to that skill, not copies of the workflow.
There is no hard-coded model. MCP invokes `agent-bridge serve` with a fixed
`BRIDGE_PROJECT_ROOT` in the local process environment. Run the CLI health
check, confirm the host actually discovered the skill, agent (where supplied)
and MCP tools, and execute a controlled dogfood task before treating any native
integration as verified.

OpenCode's configuration is the V2 format; V1 needs the documented migration.
Codex's portable plugin manifest does not establish plugin-local custom agent
discovery, so the separate workspace agent is the supported export form.

## MCP and external API

MCP is the external, process-separated API: launch `agent-bridge serve` over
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
with other CLI/MCP owners for the same project. It opens its store inside an async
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

# Project-local verification feature map
A small feature index for selecting **actual user journeys**, not a replacement
for requirements, RTM, test suites, task approval, or an alternative execution engine.
AOK's project map includes local operator surfaces, private HTTPS companion, desktop distribution and mobile companion. Individual projects own their
feature names, test drivers, requirements, evidence and environment limitations.
For current AOK release results see [QC scenario status](../qa/current-release-qc.md); maps
remain plan contracts, not static PASS tables.

## Use from the project root

```sh
aok verification list
aok verification plan artifact-layout
aok verification evidence artifact-layout --task-id T0001
```

MCP: `bridge_verification_map` actions list, plan, evidence. SDK: `list_features`,
`plan_feature`, `recorded_coverage`. CLI, MCP and SDK share the read-only
implementation. No command is executed by these entrypoints. Only plan one
feature at a time; the list does not read any detail files. Sweep in the
index's order when impact requires it, not by default.

The map directory is owner-configurable with `artifacts.paths.verification_map`
in `.aok/settings.yaml` (default `docs/verification`). For feature/module scoped
directory templates, pass `--scope-feature` or `--module`; the feature ID selects
the row in that directory's index. No fallback or creation. The index contains
version and stable lowercase feature IDs/titles. Each ID names an adjacent
`<id>.json` (version, source IDs/paths, preconditions, and cases). A case declares
kind/surface, requirement IDs, real entrypoint, user steps, observable expected
result, evidence needed, and either an existing project driver with command or
an explicit blocked reason. Do not fabricate IDs, test results or drivers.
See the installed orchestration skill's
`references/project-verification/index.example.json` and `feature.example.json`
for intentionally incomplete authoring starters. Cases and command limits are
bounded; split large plans into scoped tasks if needed.

## Project-owned skill

Copy the installed orchestration skill's
`references/project-verification/project-skill.md` to
`.claude/skills/verify-project/SKILL.md` (Claude) or
`.agents/skills/verify-project/SKILL.md` (Codex/Antigravity) when explicitly
adopting it; adapt to existing project conventions. Other compatible hosts can
use the exported starter. Do not overwrite an existing project-local skill.
The AOK kit installs/exports the starter, not an automatic new global skill.
This repository's local host entrypoints reference one project-owned
[verification guide](project-skill.md). They are not managed runtime rules.

## Evidence discipline

Review driver/source authority and execute only in approved scope. For an
orchestrated controller task include the plan's `binding` as a standalone line
in `context` and the relevant exact commands in `verification_commands`, with
accepted criteria and all existing business/scope gates. AOK reuses its existing
runner, allowlist, sandbox and approval/recovery. The map does not authorize,
assign, start or approve a task. Direct project QC may run its existing driver
and capture its own receipt; do not present direct tests as AOK task receipts.

The binding covers the selected index entry, exact feature file, declared source
and driver bytes. Another feature's unrelated file need not be read. Evidence
reads the latest real AOK task receipt and returns recorded check states only;
missing bindings/checks, changed map/source/driver, blocked cases and failed
attempts cannot become current PASS. `RECORDED_CHECK_PASS` is historical command
evidence, not proof of semantic coverage or current worktree/product behavior.
Inspect actual assertions, required artifacts, candidate and tested environment;
existing whole-task source and review guards remain authoritative.

For AOK's own pytest-based map the project-local wrapper
`scripts/verify_project_checks.py` sets QA_E2E for explicit pytest nodes and
requires a nonempty, unskipped JUnit receipt plus exact collected/selected/executed node identities. It ignores ambient pytest addopts/plugin autoload and project addopts filters; deselection, xfail, skipped, extra or missing selected nodes cannot yield PASS. This is a test-selection guard, not proof against malicious project test code. Other projects may use native
Playwright, Maestro, pytest, Go, Node or API harnesses instead; never force a
technology or claim a missing driver is available. Native/model/auth/hosted
scenarios unsupported in the fixture are explicitly blocked.

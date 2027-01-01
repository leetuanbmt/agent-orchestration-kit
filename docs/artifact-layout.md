# Project artifact layout

AOK does not prescribe a documentation tree. The owner declares semantic artifact
directories in `.aok/settings.yaml` under `artifacts.paths`. Resolution is deterministic and
shared by CLI, MCP and SDK; it is **directory guidance, not source approval or authorization
to read/write outside the task's reviewed scope**. Existing documents and their IDs remain in
place. An owner may leave any key out to use its conventional default.

## Choose a layout, not a role directory

Flat project:

```yaml
version: 1
artifacts:
  paths:
    requirements: docs/requirements
    user_stories: docs/user-stories
    detail_design: docs/dd
    testcase: docs/testcase
    test_plan: docs/test-plan
    module_plan: docs/plans/modules
    task_plan: docs/plans/tasks
```

Feature-first project:

```yaml
version: 1
artifacts:
  paths:
    requirements: docs/${feature}/requirements
    user_stories: docs/${feature}/user-stories
    detail_design: docs/${feature}/dd
    testcase: docs/${feature}/testcase
    test_data: docs/${feature}/test-data
    test_results: docs/${feature}/test-results
    task_plan: docs/${feature}/tasks/${task}/plan
    traceability: docs/${feature}/traceability
```

Mixed-layout monorepo with existing documentation standards:

```yaml
version: 1
artifacts:
  paths:
    architecture: architecture
    adr: architecture/decisions
    api_design: modules/${module}/docs/api
    data_design: modules/${module}/spec/database
    requirements: specifications/${feature}/requirements
    user_stories: specifications/${feature}/stories
    detail_design: modules/${module}/docs/${feature}/dd
    module_plan: modules/${module}/docs/plan
    task_plan: modules/${module}/docs/tasks/${task}
    testcase: qa/${module}/${feature}/testcase
    e2e_evidence: qa/evidence/${module}/${feature}
    release: operations/releases
    runbook: operations/runbooks
```

These snippets are sparse overrides. Merge the `artifacts` section into existing
settings; do not replace runtime settings, business pins or host integration selection.
See the full [settings template](../templates/aok.example.yaml). The placeholders
`${feature}`, `${module}`, `${task}` each represent one explicit directory segment, not a
glob or string substitution in a filename; no default feature is invented. Select scope
from actual project context or request it from the owner when materially ambiguous.
Portable NFC Unicode and interior spaces are supported; traversal, absolute paths,
wildcards, protected control paths, symlink/junction components and unknown placeholders
are refused. Provider-specific write rule restrictions can still deny a directory which
the read-only resolver finds safe. Never relax those permissions to force an artifact write.

## 34 semantic types

Types represent information and deliverables, not dedicated agents. One file can cover
multiple types if the existing project convention provides equivalent traceable evidence.

| Responsibility / purpose | Semantic keys |
|---|---|
| Discovery & project context | `project_overview`, `fde`, `fde_discovery`, `uat` |
| Requirements & business analysis | `requirements`, `user_stories`, `detail_design`, `traceability`, `business_understanding`, `business_challenges` |
| Architecture / solution / design | `architecture`, `adr`, `api_design`, `data_design`, `ui_design` |
| Development | `frontend_common`, `backend_common`, `module_plan`, `task_plan` |
| QC / verification | `test_plan`, `testcase`, `test_data`, `test_results`, `e2e_evidence`, `regression_evidence`, `verification_map` |
| Engineering leadership | `lead_review`, `lead_handoff`, `project_knowledge` |
| DevOps / SRE / lifecycle | `devops`, `runbook`, `release`, `incident` |
| Security | `security` |

Source/reference docs may already exist as Markdown, spreadsheets, external ticket specs
or other formats; the resolver does not parse or approve their contents. Use authorized
sources and project-specific tools. The template pack is reusable guidance, not a mandatory
list of deliverables or a source of truth. Default values include docs/requirements,
docs/dd, docs/user-stories, docs/testcase, and docs/artifacts for other operational evidence;
the full template lists each key.

## Resolve, inspect, and configure

Run in the intended project/worktree:

```bash
aok artifacts inspect project_overview traceability frontend_common backend_common api_design --json
# Add explicit scope if the selected configured paths use feature/module/task placeholders.
aok artifacts resolve detail_design user_stories testcase --feature billing --json
aok artifacts inspect requirements detail_design testcase --feature billing --json
aok artifacts resolve task_plan --module payments --task TASK-001 --feature billing --json
aok config-set artifacts.paths.detail_design 'docs/${feature}/dd'
# An authorized human applies only after reviewing the preview:
aok config-set artifacts.paths.detail_design 'docs/${feature}/dd' --apply
aok config-check
```

Use `bridge_artifact_paths(types=["detail_design","testcase"], feature="billing", inspect=true)`
through an AOK MCP host; omit inspect or set false for exact resolution.
For SDK:

```python
from bridge.sdk import inspect_artifact_paths, resolve_artifact_paths

inspection = inspect_artifact_paths("/path/to/project", ["requirements", "testcase"],
                                    feature="billing")
paths = resolve_artifact_paths("/path/to/project", ["detail_design", "testcase"],
                               feature="billing")["paths"]
```

Inspection checks only configured and a bounded set of conventional directories (flat and
supplied feature/module candidates). It does not recursively scan documents, source-control
history, cloud drives or every project root. It cannot tell whether two existing files have
the same meaning, whether a requirement is approved, or whether the contents are stale.
The caller must perform read-only analysis of selected candidate documents.

| Status | Action |
|---|---|
| `EXISTS` | Directory exists. Check actual documents, approved revision, stable IDs, authority and criteria. |
| `MISSING` | Acceptable for new authoring; BLOCKED if the existing artifact is required evidence. |
| `ALTERNATIVE_PRESENT` | Conventional alternate exists but configured target is missing. Owner reviews before changing mapping. No fallback. |
| `CONFLICT` | More than one candidate exists. Compare provenance/authority; do not select by mtime/name alone or auto-merge. |
| `UNSAFE` | Symlink, non-directory, escaping/protected path or other unsafe candidate. Hold and ask owner to correct. |

A direct `resolve` returns the exact configured directory, regardless of alternate documents;
it does not create it or grant permission. Do not confuse configured location with directory
existence, approved requirements, business understanding, or QC PASS.

## Project lifecycle and role workflow

| Project situation | Role decision and observable evidence |
|---|---|
| Greenfield (no docs) | FDE/BA clarify the goal and draft only required requirements/stories/AC as a scoped document-authoring task. Missing target directories are normal; create only after review. Owner approves authoritative source and independent business challenges/answers before dependent design/code. Do not force every template. |
| Brownfield (already has docs) | Read-only discovery of real existing docs, IDs, project manifests, tests, runtime behavior. Inspect the bounded layout, report additional actual directories, propose sparse mapping; owner chooses authoritative documents. No forced move or overwrite, no guessing business rule from current code. |
| New feature / module / monorepo | Resolve exact feature/module/task scope. Shared architecture is referenced, not copied per module; existing local test command/toolchain follows actual module. Map REQ/US/DD → task plan → testcase/evidence; do not confuse equal folder names across modules. |
| Change request or documentation change | Identify affected REQ/US/DD/ADR/API/UX/test cases/release docs before writing. Classify ADD / UPDATE / DEPRECATE / NOCHANGE by stable ID and source version. Produce draft revision rather than editing an approved pin within dependent task scope; owner re-approves source and challenge. Recheck downstream evidence and run impacted independent product checks. Do not change expected tests merely to match implementation. |
| Rename/delete/move docs | Preserve source history, stable IDs, references and old/new path/digest; owner chooses destination and authorizes migration. Re-pin changed source and resubmit tasks where evidence is stale; resolver never moves files. |
| Bug investigation | Read-only task with exact reproduction and evidence path. No edits of requirements/product. Bug fix is a separate scoped task with independent regression. |
| Refactor / technical migration | Architecture/DEV map baseline behavior, interfaces/data differences and rollback; QA verifies invariants, migration/recovery and regression. No new BA artifacts unless business rules actually change. |
| UI/UX Design | BA validates user flow/rules, designer resolves UI spec directory and creates reviewed states/flows; DEV implements only after authority; QC checks actual runtime parity and accessibility. |
| QC / E2E / Lead handoff | QC resolves exact testcase/test-data/evidence and derives oracle from approved source, separate from implementation. Lead references task ID, acceptance/TC IDs, exact commit/checks, stale evidence/refusals and authorized handoff. |
| DevOps/security/incident/release | Resolve runbook, release, incident, threat model and evidence paths. Read-only assessment separate from permitted remediation/deploy; no production action without owner. |

The P0 policy is to support these journeys without overengineering: no mandatory directory tree,
role-specific agents, autonomous migration, automatic authority, or auto-creation. Document
project path conventions in settings; all actual writes still use AOK's TaskSpec scope or a
separately authorized human-maintenance workflow.

## Prompt: understand existing project artifact convention

```text
Inspect this project read-only. Start from actual Git tree/manifests and existing
documents rather than assuming docs/artifacts or docs/<feature> exists. Identify
requirements, user stories, detail design, architecture/ADR/API/data/UI, module/task
plans, testcase/test data/evidence, handoff, release/runbook/security artifacts required
for the requested workflow. Call AOK artifact inspection with the selected types and
explicit feature/module/task scope. Report configured vs actual directories and missing,
competing, unsafe and out-of-convention documents. Preserve existing IDs, names and
formats; identify authoritative source/revision separately from location. Propose
minimal .aok/settings.yaml overrides for owner review; no write, move or automatic
approval. On a new project, propose only the necessary target directories.
```

## Prompt: hand over an artifact-related change

```text
Resolve the approved semantic artifact paths for this exact feature/module/task.
List ADD/UPDATE/DEPRECATE/NOCHANGE and impacted stable REQ/US/DD/TASK/TC/EVIDENCE IDs.
For a business change, record source path/version/digest and obtain owner-reviewed new
decision plus challenge/response before dependent work. Derive QC expected outcomes
independently, and rerun affected product/regression/negative tests. Use only actual
files/settings, no stale fallback, duplicate generated docs, or broad allowed paths.
Return exact paths, commit, check results, missing authority/evidence and verdict.
```

See [Business Understanding Gate](harness/business-understanding.md), [role templates](../.claude/skills/agent-orchestration/references/engineering-artifacts/README.md)
and [Prompt Book](prompt-book/README.md). Source pins and review evidence are independent of
artifact path resolution.

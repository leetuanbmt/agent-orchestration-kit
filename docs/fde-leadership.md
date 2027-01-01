# FDE and engineering leadership, 2027

AOK is a local engineering execution and evidence layer, not an organization-wide project management service. The goal is to help an individual engineer or lead turn customer requirements into bounded implementation, independent verification, actionable reviews and explicit handoffs across existing coding agents, without extra agent roles for each human profession.

## Architecture

- **Human-owned inputs:** approved business sources, task specification, acceptance criteria,
  risk and local responsibility labels. Label changes are audited separately from the immutable
  execution specification.
- **Shared execution core:** existing state machine, account/provider routing, project and account
  locks; intent determines read-only versus implementation behavior. No agent per profession.
- **Independent evidence:** deterministic tests, protected scope and Git committed-range packet;
  approval remains human. CLI, MCP/SDK and local UI consume the same stored state.
- **Deployment boundary:** no remote organizational identity or production execution permission
  is created. Remote collaboration needs a separate identity, authorization and isolation design.

## Workflow

1. **Discover (FDE/BA):** inspect the project and owner-approved business decisions. Record actors, invariants, transitions, acceptance criteria and unresolved questions. Resolve business authority and pass the [Business Understanding Gate](harness/business-understanding.md) before design/implementation; never invent approval. Select the minimum role artifacts from the installed engineering artifact index.
2. **Assign (Lead):** create a scoped task with its intent and risk. Optionally assign a local human responsibility label with an auditable reason; this does not change the executor agent or account.
3. **Implement (DEV):** reuse provider routing, worktree/account locks and scope. Preserve unrelated code. For collaborative writes enable `runtime.require_linked_worktree: true`, run each writer in a dedicated task checkout, and review the committed range before explicit integration. Same-file concurrent edits inside an active task checkout are unsupported. For bug investigation, review, incident diagnosis or release-readiness assessment use read-only assessment; run build/test outputs and fixes as separate scoped tasks.
4. **Verify (QA):** run deterministic checks tied to acceptance criteria, including negative, permission, recovery and planted-defect cases where warranted. A successful command is not proof of arbitrary business semantics.
5. **Review (Lead/FDE):** inspect task results and independent branch evidence. For existing member code choose exact base/head, including the preceding branch in a stacked PR, instead of assuming main. Record findings and send rework to its accountable member.
6. **Ready (DevOps):** prepare local build, package, recovery and release evidence with the release_readiness task kind. Actual deployment/merge and sensitive approval remain human-controlled.

## Capability matrix

| Area | AOK capability | Boundary / status |
|---|---|---|
| Solo engineering | CLI/MCP/SDK, local Web/TUI, task contracts, execution and review gates | Existing; this increment adds intent/risk and local handoff |
| FDE/BA | Owner-pinned sources, separate challenge and assessment artifacts, pre-design digest gate, criterion-to-command coverage | Deterministic evidence gate; real customer and model understanding validation is external |
| DEV | Greenfield, brownfield, feature, change request, bug, refactor, migration, UI/docs | Existing typed kinds; behavior changes need legitimate source evidence; technical bugs may use reproduction evidence; use `bug_investigation` for a read-only causal trace before a separate `bug` fix |
| Lead independent branch review | Explicit immutable base/head, complete changed-file inventory, exact digest, redacted patch, deterministic whitespace and protected/binary findings | Implemented local CLI; semantic review still human or independent reviewer, not automatic approval |
| QA | Independent existing checks, verified snapshot, failure/negative cases and recovery | Fixture regression; real model/project pilot required |
| DevOps and incidents | High-risk incident and release_readiness read-only assessment | Local diagnosis/evidence, never production access/deploy |
| Local team handoff | Human-confirmed local member label, assignment history and reason in result, summary/API metadata | Implemented; not authenticated team identity, remote sharing, RBAC or notifications |
| Hosts/providers | Existing native/observer capability policy, provider lifecycle | Native support depends on verified platform/auth/security gates; no uniform execution claim |

## Lead review of a member's existing branch

    aok branch-review --base feature/previous-branch --head feature/current-branch
    aok branch-review --base feature/previous-branch --head feature/current-branch --expect-digest <prior-digest>

Choose the actual base (ancestor of the head) and head explicitly. The command reads Git committed objects only; dirty worktree contents are not included. It returns commit IDs, changed-file inventory, digest binding Git raw object metadata, inspected patch and check output, deterministic findings with file/line where available. A second call must match prior evidence or refuses. It runs no model, arbitrary project command, checkout/commit/merge or deployment; it does not write the task database. External Git is resolved through the trusted runtime boundary and checkout PATH/loader controls are excluded.

![Actual CLI committed-range evidence with a blocking finding](images/cli-branch-review.svg)

READY_FOR_REVIEW means a bounded packet was collected, not approval or absence of semantic defects. BLOCKED (exit 1) covers findings or incomplete inspection, including protected, binary, submodule and redacted changes. Protected patch content is omitted; inspect locally with appropriate permissions. Oversize, invalid refs, unavailable objects, divergent base or ref drift refuse. A member branch with explicit ancestor can be reviewed without checking it out. Complete semantic review and independent testing remain required to approve delivery.

## Human accountability

    aok assign-member T0001 --member "QA Linh" --reason "Verify negative and recovery cases"
    aok result T0001
    aok assign-member T0001 --clear --reason "Ready for lead review"

Assignment requires the local human terminal to type the task ID. Member is a local responsibility label, not an authenticated identity, provider account, permission or author. The assignment event records previous/new labels, reason and timestamp; it does not change the task spec, source decision, verification fingerprint, AI route or task state. Existing tasks migrate the new nullable member column. CLI status/result and local SDK/MCP summaries expose kind/member; result includes recent assignment history; Web and TUI task detail display kind/member; the TUI displays the latest handoff reason. No new remote share, messaging or team RBAC.

![Actual Web task detail after PTY member handoff; incident is high risk and not yet verified](images/web-fde-member.png)

Both captures are from the working AOK CLI/Web UI; the member label is synthetic and is
not an authenticated team identity.

## Roadmap and release gates

- **Now:** local committed-diff packet, owner-controlled member handoff, conservative risk floor, read-only provider scope for bug investigation/review/incident/release readiness. Preserve existing agent roles and execution workflow; no rewrite.
- **Next:** structured semantic findings and separate read-only reviewer invocation after native provider permission gates; richer UI handoff workflows; actual customer project and repeated multi-model pilots. No always-on agents or team server by default.
- **Later:** shared team collaboration or remote auth only with explicit identity, authorization, tenant data isolation and operational design; no current claim.

The [real AOK snapshot pilot](artifacts/fde-real-project-pilot.json) exercised seven intent families with a deterministic fixture provider, real task handoff/verification, a planted source-level startup regression, and Git evidence. This is workflow evidence, not real model or customer acceptance.

Production readiness requires actual customer/project semantics, native provider/version/sandbox compatibility, platform installation/recovery and independent tests. See the [acceptance and evidence report](artifacts/fde-lead-implementation.md).

For a lost provider session (`SESSION_LOST`), explicitly use `aok resume <id> --fresh-session` (MCP/SDK `fresh_session=true`), or select Fresh provider session in TUI/Web. The failed attempt and rejection remain recorded; external effects cannot bypass the reconciliation latch. No automatic retry of a rejected thread.

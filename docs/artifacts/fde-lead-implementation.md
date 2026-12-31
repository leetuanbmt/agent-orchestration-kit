# FDE / Lead 2027 — scope, decisions and evidence

Base: f8fe051ccf834c17c6947f3d997b70517e907ed1 on runtime/provider-lifecycle. This branch inherits platform/naming/runtime work; it is not a branch from main. Intent and responsibility are independent of agent/provider roles. No production execution, remote access, merge, deployment, messaging or identity changes.

The architecture already provides business-source approval, task contracts, typed states, dependency scheduling, verification evidence, quota/account locks and source-bound human approval. Extend these instead of another orchestrator. New local features: incident/release readiness intent; impact-based risk escalation in context/scope/criteria; read-only provider assessment for review, incident and release readiness and independent change rejection; explicit base/head committed-diff review packet; transactional local human responsibility handoff. Routine task shape is unchanged and old databases migrate the nullable member column.

## Acceptance matrix

| Scenario | Observed evidence | Result |
|---|---|---|
| Lead existing stacked branch | Actual temporary Git repo with parent-only file, member change and dirty worktree; packet includes only member committed file; every file hash unchanged; changed head invalidates prior digest | VERIFIED (fixture Git) |
| Planted review defect and security | Real whitespace defect yields file/line finding; protected .env bytes omitted; credential-shaped synthetic content redacted, packet blocked; oversized output rejected; invalid/divergent refs refused | VERIFIED (fixture Git) |
| Greenfield/Brownfield/CR/migration contract | Existing source-backed gate preserved; missing change request source rejected; production/financial/migration context elevates risk | VERIFIED contract; complete real project flows NOT RUN |
| Routine bug and release readiness | Routine bug accepted without fictitious business contract; production context high; release readiness high/human required | VERIFIED contract |
| Incident/review assessment | Read-only provider scope; deliberate fixture provider bypasses its fake read-only policy and writes in-scope file; independent scope gate rejects completion | VERIFIED fixture; actual native provider containment BLOCKED |
| Local accountability | Real typed-confirmation interactive PTY assignment; noninteractive command denied; old/new labels and reason stored; provider, state and task spec/hash unchanged; clear recorded | VERIFIED Linux fixture; remote team authentication unsupported |
| Local branch review entrypoint | Real python -m bridge branch-review succeeds for evidence collection and returns exit 1 for planted finding | VERIFIED Linux |
| Actual AOK repository range | Sanitized fde-lead-dogfood.json: real runtime commit range, 20 changed files, one finding, exit 1/BLOCKED, repeat digest identical, Git status unchanged | VERIFIED committed-diff tooling; code semantics NOT RUN |
| DevOps release and production incident | Local scope only; production environment, incident, restore not accessed | BLOCKED for production |
| Cross-platform native / real providers | Existing host capabilities remain; no credentials/session used; model parity/cost not measured | BLOCKED |
| Shared multi-tenant service | Local member labels are metadata, no authenticated user identity or remote access | NOT IMPLEMENTED |

## Test evidence

Linux actual source/real subprocesses, isolated scratch Git repositories and homes.

- tests/integration/test_fde_lead.py: 21 passed (final focused run in 2.57 s).
- Combined with docs sync, CLI help, core and storage migration: 68 passed in 7.91 s.
- Existing master-contract subset: original base and candidate both 7 passed / 3 failed, identical failure IDs. Local default verification backend unavailable; failed checks remain failed, not waived.
- The real committed AOK range dogfood is BLOCKED rather than falsely approved; output redaction/incomplete inspection is a review finding even when Git diff check exits 0.

Real project/multi-model dogfood must verify customer semantics, success/false PASS, rework, human interventions, measured token/cost per success and platform constraints on identical snapshots. Scripted providers are not model-quality evidence.

## Design limits and roadmap

Independent packet is not an AI semantic verdict or merge action; customer/member code is never automatically sent to another system. Provider read-only assessments use read-only profile and no Bash/hook allowance; explicitly selected and human-reassigned read-capable provider agents may assess but cannot run implementation tasks; default/account-only routing remains existing executor policy. existing deterministic verification commands remain subject to configured verification sandbox and scope enforcement. A violating fixture may write before the independent scope gate detects it; no claim of OS enforcement beyond verified providers. Real branch packet performs no provider launch, arbitrary test, checkout/write/state mutation. Human changes are never automatically rolled back.

Next: structured semantic findings and controlled independent reviewer invocation, role-appropriate workflow examples, actual project pilots and richer UI handoff affordances. Remote team service/RBAC is a separate design gate, not included. See [FDE leadership product vision and capability matrix](../fde-leadership.md).

## Trust hardening and historical evidence regression

After independent review, branch review now discovers the lexical worktree boundary before any Git invocation, validates it through trusted external absolute Git, strips checkout PATH and loader/credential environment controls via runtime trust, and unions default protected paths with all overrides. The planted checkout Git was never executed; a real externally resolved fixture wrapper observed none of the synthetic loader/credential variables, and CLI discovery preserved the same boundary. Default .env protection still blocked when the caller supplied an empty protected path list. Isolated authorization/privacy/credential/production markers in each context/scope/criterion/path field independently forced human approval. A handoff performed after review preserved the exact existing attempt verification and review history, state, spec, agent and account. No historical evidence was rewritten. Explicitly selected and reassigned read-only AGY fixture completed only an assessment to REVIEW; a bug implementation pinned or reassigned to it was refused. No native AGY permission or auth proof.


## Integrated stack follow-up

The FDE branch inherits the user-requested provider/E2E screenshot commit 578d4dd
(remote-equivalent 44093ba, not main). Independent review identified and remediated
checkout-controlled Git execution for committed-range reviews: lexical worktree boundary,
trusted absolute external Git, scrubbed environment/loader/path controls and union of default
protected paths. 21 focused FDE regression scenarios passed. Historical task contracts and
verification fingerprints are never retroactively rewritten. Recreate/reverify old unfinished
assessment tasks to apply the new intent gate.

- Integrated local suite: **60 passed** (FDE, actual PTY provider and member E2E,
  real browser accountability and XSS-safe labels, TUI render, CLI, provider regression).
- Actual browser capture: [Web task responsibility](../images/web-fde-member.png);
  actual local Git evidence view: [branch review](../images/cli-branch-review.svg).
  BLOCKED remains explicit where content is redacted or needs inspection.
- [Real project workflow pilot](fde-real-project-pilot.json) executed seven scenarios
  on a disposable committed AOK snapshot: Greenfield, Brownfield, Change Request, Migration,
  Bug, Incident, Release Readiness. All used actual CLI create/execute/verification, two
  human-confirmed PTY handoffs per task and review. High-risk tasks required typed approval.
  Planted a genuine module entrypoint regression and restored it; independent subprocess
  verified actual AOK help. Incident/release assessment had no worktree mutation. The Git
  committed-range packet/digest replay matched, NOT semantic approval. Candidate snapshot
  and fixture scope are in the JSON; no authenticated native inference or real customer
  requirement was claimed. The synthetic fixture opted out of verification confinement only
  on the restricted cloud; the production policy and hosted regression gates are unmodified.
- Remote collaboration/RBAC, production incident/deployment and live multi-model
  dogfood remain blocked for lack of authorized sessions/infrastructure. The local member
  label and append-only handoff are accountability metadata, not team permissions.

### Windows observer line-ending regression

The first native Windows read-only review run found one failure, not an execution
permission issue: the fixture used Path.write_text with platform-default newline
translation while the test repository explicitly set core.autocrlf=false. The
result was a committed CRLF change; Git's default diff --check correctly flagged
trailing whitespace. Reproduced on Linux with the same CRLF bytes and Git config.
The clean fixture now explicitly writes LF, and a separate test commits CRLF bytes
on every host, checks a BLOCKED result under the repository's strict whitespace
rules, then verifies READY_FOR_REVIEW when that repository enables cr-at-eol.
The evidence digest changes with the check result. No production whitespace gate
or security behavior was weakened. All 22 focused branch/FDE tests passed locally;
exact-head hosted Windows confirmation remains required.

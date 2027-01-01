# Business Understanding Gate

A passing compile, test command or self-reported explanation is not evidence of business understanding. Before AOK starts a business-impact design or implementation task, the owner must approve a bounded, source-backed assessment of that exact task. This is a deterministic **evidence and traceability gate**, not automated proof that an arbitrary AI model truly understands a customer domain.

## When it applies

The gate is required for greenfield, brownfield, feature, change request, UI, security and migration task kinds, and for other editing tasks that explicitly carry a business contract. A technical bug reproduction, documentation-only change or behavior-preserving refactor without business impact does not need invented business documents. Declare the actual task kind; AOK cannot infer every semantic impact from arbitrary English text, so the owner must not misclassify a business change as routine. Read-only discovery/review may collect evidence before approval; it cannot authorize editing/design execution.

The gate covers every actor, invariant, transition, effect and exception in the task's business contract and every acceptance criterion. There must be at least one owner-defined boundary, negative, conflict and recovery challenge, with explicit expected outcomes; use additional cases where required by the domain. Empty, unresolved, stale, mismatched or unapproved evidence refuses dependent work.

## Practical workflow

1. **FDE/BA discovery (read-only).** Read the authoritative business decision, actual flow and historical evidence. Record actors, invariants, state transitions, effects, exceptions, assumptions and unresolved questions. Write User Stories and business Detail Design *inputs* (the behavior and rules; defer solution design). Stop on inconsistent or unapproved business authority.
2. **Owner/QC sets independent expectations.** Add concrete challenge inputs and expected outcomes, linked to numbered acceptance criteria and existing decision source paths. Use independent sources or approved customer decisions, not implementation output. For a genuine comprehension assessment, give the analyst only the inputs, not the expected outcome list. Preserve the expected suite separately until answers are captured.
3. **Analyst explains and answers, without code/design edits.** Explain each exact contract item with a cited source and answer each case. Record evidence or reasoning; do not guess missing business rules. QC/owner reviews the assessment against the independent expected outcomes; resolve discrepancies with the authoritative owner. The gate uses exact expected/observed string equality; choose canonical, unambiguous outcomes (state, amount, error, side effect), not prose similarity.
4. **Pin the task subject.** Create the draft TaskSpec, including the business contract and explicit exceptions, allowed/excluded paths, acceptance criteria and verification commands. Run:

       aok business-digest draft-task.json

   This returns an unapproved subject digest, not a verdict. Put it in both evidence JSON files. The response also binds the raw SHA-256 of the challenge file. Complete the challenge and response starters under the installed engineering artifacts reference. The challenge author and response reviewer labels must be distinct from the analyst; labels are not authenticated user identities.
5. **Owner approves exact bytes.** Put the decision source, challenge and response in three distinct project-relative files outside the task's allowed write scope. Pin each path, raw SHA-256 and authority in the owner-managed `.aok/settings.yaml` `runtime.business_sources` mapping. Include both challenge and response pins under `business.understanding` in the task. Do not give implementation agents authority to change the owner configuration. The contract binds exact raw decision/evidence bytes and the task subject.
6. **Submit and execute.** `aok create task.json` (or existing MCP/SDK create) validates before insertion. Execution/resume and acceptance recheck the evidence and source pins. A failed gate is not approval; no design/edit execution is authorized. Model-based planners are read-only. For a declared business-impact plan, use `aok plan '<objective>' --kind feature` (or the equivalent SDK/MCP `kind` argument). The planner cannot downgrade the declared kind: all editing tasks must carry approved business understanding, with at least one retaining the declared kind. All emitted tasks are validated before insertion. An untyped free-text plan remains a caller classification trust boundary. No privileged configuration or owner approval is granted to a planner.
7. **Design → DEV plan → QC.** Use the role artifact index to select the minimum set appropriate to the task. Trace `REQ → US → DD → TASK → TC → EVIDENCE`. Keep product acceptance checks independent of implementation. A passing pre-design gate does not replace actual product validation, scope checks, human approval or release readiness.

## Evidence shape

In the task's `business` contract, add `exceptions` (explicit business exceptions, not empty), and:

```json
{
  "understanding": {
    "challenge": {"source": "docs/business/challenge.json", "content_sha256": "<64 lowercase hex>", "authority": "<owner>"},
    "response": {"source": "docs/business/response.json", "content_sha256": "<64 lowercase hex>", "authority": "<owner>"}
  }
}
```

The challenge is a version-1 JSON object with `subject_sha256`, `author` and `scenarios` (each with `id`, `category`, one-based `criterion`, approved decision `source`, `scenario`, `expected`). The response is a version-1 JSON object with the same subject digest, `challenge_sha256`, `analyst`, `reviewer`, empty `open_questions`, `analysis` rows (`category`, exact contract `item`, approved decision `source`, `explanation`), and `answers` rows (`id`, `observed`, `evidence`). Each item and challenge ID occurs exactly once. The source paths, digest and authority must agree with the owner-managed pins. See the installed artifact starters for field layout.

These are separate documents because an implementation agent must not be able to construct its own expected outcome, grade itself, and call that business verification.

## Migration and boundaries

Existing stored business tasks without a valid proof may be read and audited, but cannot newly execute/resume or be accepted under this gate. Do not mutate old immutable specs or silently downgrade their task kind; create a new scoped task after owner review with the new evidence and re-run verification. Existing completed records remain historical, not retroactively verified by this gate. Source changes, changed acceptance criteria and other subject changes require renewed approval and a new task, rather than reusing stale evidence.

Local owner pins are a trust boundary, not signed enterprise identity or authenticated remote RBAC. The digest and schema checks cannot prove that a human performed an independent blind assessment, that a source itself is correct, that natural-language explanations are truthful, or that this is the right business design. Native authenticated real-model pilots with held-out domain challenges, owner/customer review, cross-model benchmarks and actual product E2E are separate evidence. Never report Production Ready solely from this gate.

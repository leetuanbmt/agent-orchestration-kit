# K-001 — preserve the decisive negative evidence on task resume

Status: proposed for Lead review; the regression check below is implemented
and locally verified. Scope: AOK rework/resume and any future controller
summary of failed verification. This is project engineering knowledge, not a
grant of authority or a new runtime policy.

Observation: previous resume prompt cut a raw JSON string at 6,000 characters
and omitted the verification packet entirely when provider session identity
was lost. With two long check logs and a third failing check, the third
identity fell beyond the old prefix. Repeating the same approach could waste
the next attempt. Rejected alternative: storing or rereading whole private
provider sessions; the current bridge receipt is sufficient.

Structural fix: `bridge/executor.py` builds a compact receipt preserving every
check identity/outcome, scope violations and bounded diagnostic tails; both
same-session and fresh-session `Bridge.resume_task` paths reuse it. The actual
controlled provider + verifier regression is
`tests/integration/test_context_adaptations.py::test_resume_preserves_last_failed_check_even_after_long_logs`
(two paths). Keep the earlier historical failed attempt untouched.

Review/revisit: check the exact test, source revision and task receipt if
resume semantics, verification data shape or provider session handling changes.
A context reduction does not establish native model token savings or semantic
understanding. Do not automatically load this note for unrelated tasks.

Exact local test-source snapshots at verification (SHA-256):

- 1c5e9be97b412e9460836be7f2f32bd15daa15fd5bb68bea2a561802877a9c78  bridge/executor.py
- 581c37fd02651060439f6b5fab202478de403ce29c337891c1adad2848c49bff  bridge/service.py
- fe7f9f2ebd55d0dbd71813625fa7fa15e589ae6f833fdc9c42eb1efa5c9b526a  tests/integration/test_context_adaptations.py

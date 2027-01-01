# Documentation sync

Update user-visible behavior and docs in the same PR: CLI/MCP → `docs/cli-reference.md`; config → `docs/configuration.md` and `templates/aok.example.yaml`; security/workflow → shipped rules, skill and README; release notes → `CHANGELOG.md`. Keep English and Vietnamese README meanings aligned. Dated audit/plan reports stay immutable. `tests/unit/test_docs_sync.py` is the mechanical gate; fix documentation rather than relaxing the check.

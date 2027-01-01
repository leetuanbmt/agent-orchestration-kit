# Lead readiness dogfood after the operator workspace merge

Candidate begins from the exact verified UI source tree merged into develop as
`06b843b191f51a08e1a46607ccd366ae48c5f8c3`. This is an additive AOK artifact
pack change, not a new documentation engine, new role, or new mandatory gate.

## Executed prompt book

1. **Lead / BA:** Inspect existing project-owned artifact locations before
   constructing anything. Resolve project overview, common FE/BE, requirements,
   stories, DD, RTM, API contract, module/task plans, test plan/cases and Lead
   review. Retain authoritative files and stable IDs, report conflicts and
   explicit gaps, and avoid copying a whole template pack or changing owner pins.
2. **Independent QC:** Validate the actual candidate's artifact paths, install
   and host exports, and exercise the existing business understanding gate.
   With a valid historical verified attempt, change authoritative acceptance
   text without changing the source path or scenario IDs. Refuse approval,
   preserve historical evidence; separately check unrelated prose at the
   business-source boundary. Do not weaken whole-tree or approved-source checks.
3. **DEV / QC:** Compare the pinned OSS alternatives in `oss-research.md`;
   no new dependencies. On a disposable copy of the synthetic greenfield product,
   execute actual independent HTTP, Flutter build/test and Chromium user-path
   tests with no external financial services. Report observed rather than
   intended behavior, and retain historical P0 gaps rather than treating
   a passing subset as production readiness.
4. **Lead:** Verify exact revision, acceptance coverage, real result,
   limitations and no changed product source. AOK's deterministic gate protects
   source/evidence integrity; Markdown alone cannot prove semantic competence.

## Actual local AOK evidence

`uv sync --locked --offline`, then:
```sh
python -m pytest -q tests/unit/test_artifact_layout.py \
  tests/integration/test_engineering_artifacts.py tests/unit/test_docs_sync.py \
  tests/integration/test_platform_installer.py tests/integration/test_business_understanding.py
```

106 tests passed, including actual CLI/MCP/SDK and host export template parity.
The new independent source-drift test first reached REVIEW with genuine
deterministic verification. Unrelated prose left the existing business-source
validator satisfied; changing the approved acceptance text at the same path
rejected approval with “content changed”, without another provider call.
Historical verification and the stored spec remained unchanged. See
`test_current_business_source_drift_retains_historical_green` and the actual
`post-ui-preflight.log`. Affected RTM rows must be marked STALE / NEEDS REVIEW;
this is an author/reviewer reporting convention, not an automatic Markdown
RTM parser. Whole-tree approval integrity remains unchanged.

## Actual greenfield project artifact discovery

On a disposable checkout of a real synthetic product with existing project
docs, ran `aok artifacts inspect` and `aok artifacts resolve` for 13 semantic
types. After explicit fixture-only settings mapping of existing overview,
FE/BE common, and Lead review locations, all 13 returned existing nonempty
directories. All 165 project document SHA-256s, runtime settings, and existing
business pins were unchanged; only the disposable settings file was modified.
The original project checkout remained clean. Private product content is
intentionally not copied into the public AOK repository.

This proves discovery, mapping and distribution, not automatic semantic
quality of the documents or authority to write them. No model or live provider
auth execution is claimed.

## Independent actual product re-verification

Original full preflight after isolated writable Flutter tool-state configuration:
HTTP 11/11, Flutter 4/4 widget tests, analyze and release browser build PASS;
desktop user path PASS, responsive mobile initially FAIL. The captured ARIA
snapshot exposed the intended menuitem after a timing-sensitive locator had
incorrectly selected a fallback text query. QC changed only the test locator
to wait for the exact accessible menuitem, without relaxing timeout or assertions.
Targeted rerun on a disposable copy and the prior build matched against all
82 app/backend source files: desktop and phone viewport both PASS. Fresh
supplemental HTTP/OpenAPI contract checks passed (including a server failure
with unchanged state); no native mobile, hosted auth or committed-but-lost
client response remediation claimed. Initial failures remain recorded, not
overwritten with a green result. Ten fresh browser screenshots and the
Prompt Book, source manifest, exact build receipt and negative/positive
logs are kept in the authorized private pilot PR, not copied to public AOK.

This distinguishes product behavior from successful harness execution: the
private synthetic demo still has release-blocking auth and unknown-success
client recovery gaps. No production-ready or cross-model equivalence claim.

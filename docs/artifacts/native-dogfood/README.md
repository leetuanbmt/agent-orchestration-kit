# AOK Native & Web self-dogfood — scope, findings and evidence

## Product decision

Source: AOK `develop` 1266b04baa8f6d52b3142095af15c89ec634eecb. Reference: Orca source at [752660d](https://github.com/stablyai/orca/blob/752660d73be1bc9be5a3b3d4dc7d5410056e1f3b/docs/ARCHITECTURE.md), [v1.4.329 distribution](https://github.com/stablyai/orca/releases/tag/v1.4.329). Adopt platform distribution, native shell with one shared runtime and scoped paired client. Do not copy Electron/relay/cloud complexity or alter provider subscription policies. Existing Python CLI/TUI/MCP/SDK remain authoritative. Native Windows remains observer-only; public cloud/multi-tenant remote execution is out of this increment.

### Detail design / scope and acceptance

| ID | Requirement / user story | Acceptance | Test cases |
|---|---|---|---|
| R01 | Owner views AOK from a separate browser/app on a trusted network | Exact TLS host; selected project only; no account discovery | C01, C02, C03 |
| R02 | Owner pairs without pasting secrets into a URL | Same-origin POST, one-use code, Secure HttpOnly Strict cookie; expired and wrong code refused | C01, C04, C05 |
| R03 | Owner inspects task, independent checks, and recovery state | Shared real dashboard shows REVIEW, no task actions; no raw logs | C03, C06 |
| R04 | Owner can recover from pairing mistake/restart | Wrong code shows actionable retry, exhausted codes refuse; after host restart old cookie fails | C04, C05 |
| R05 | Lead can dogfood AOK against its own product | Planted actual UI defect fails independent check, AOK task restores only allowed file, reverify, human review not fabricated | C07 |
| R06 | Existing local Web/Desktop/CLI stay compatible | Existing integration suites green | C08 |

Design: `aok companion` takes explicit `--project`, private IPv4 bind, TLS cert/key and exact hostname. A separate listener uses the existing dashboard view functions, with read-only server policy, scoped projects, no account inventory lookup, no raw attempt log route, and no new execution endpoint. Pairing TTL 10 min, max eight invalid attempts, session absolute 1 h. Session cookie held in memory; process close invalidates it. TLS minimum 1.2. CSP denies external forms, subframes and objects. Connection concurrency is bounded; this is not a public server or fully hardened enterprise service.

## Test cases / results (local)

| Case | Scenario / actual method | Expected | Result |
|---|---|---|---|
| C01 | Real installed CLI, native TLS socket and real Chromium with disposable CA in NSS | Pair form opens; correct code redirects; no cert override | VERIFIED |
| C02 | Real HTTPS request with foreign Host, cross-site Origin, no cookie, untrusted cert | 421/403/401, SSL validation failure | VERIFIED |
| C03 | Real dashboard task drawer, desktop 1280x900 and mobile viewport 390x844 | REVIEW with evidence; no mutating actions/raw log; only selected repo | VERIFIED_WEB only |
| C04 | Real browser wrong code/replay; API 8-attempt cap | 403, actionable retry; replay blocked | VERIFIED |
| C05 | Absolute expiry, new server rejects old cookie | 401, restart required | VERIFIED_TLS |
| C06 | Real POST/PUT/PATCH/DELETE/OPTIONS on action endpoint, other project and log route | 405/404; database/source unchanged | VERIFIED |
| C07 | Actual AOK `init` → `create` → `execute` → `result` on a disposable real AOK clone | Planted heading fails; deterministic provider restores exact source; scoped diff and check PASS; REVIEW | VERIFIED_FIXTURE, native AI not run |
| C08 | Existing TLS/local Web/Desktop CLI integration tests | No regression | 84 combined regression tests passed, zero skipped (31.84s) |

See [browser receipt](browser-dogfood.json), [task spec](task-spec.json), [pair form](pair-desktop.png), [desktop Web task](web-desktop-task.png), [mobile browser task](web-mobile-viewport-task.png), [local account routing](web-local-routing.png). The mobile screenshot is a viewport, not Android/iOS native. No credentials or pairing code in these artifacts. Actual result remained REVIEW; no owner identity or approval was fabricated. Sandbox `none` was used only for the disposable controlled fixture, because this host lacks the production sandbox backend.

## Findings from actual dogfood

| ID | Finding and root cause | Remediation / evidence |
|---|---|---|
| DOG-01 | HTTP-level tests passed, but Chrome form navigation sent `Origin: null`, `Sec-Fetch-Site: same-origin` because the pairing page inherited `Referrer-Policy: no-referrer`. Exact Origin check rejected HTTP 403. | Pair-only same-origin referrer policy (no cross-origin referrers, no code in URL). Preserve strict Origin/CSP, reject null. Actual same-browser path changed 403 → 303 → Live; permanent browser test is part of CI. |
| DOG-02 | Wrong/replayed code returned raw JSON; an ordinary user could not recover without manually navigating back. | Real readable 403 form with actionable message, no echoed code; actual wrong-then-correct and replay tested. |
| DOG-03 | Source inspection during dogfood: existing local dashboard assumes logs and fresh `aok web` link. Companion denies log and expires the session; querying local-only log repeatedly or showing incorrect recovery guidance wastes calls and confuses mobile users. | Companion-specific view mode marker, skip attempt log fetch, display host-specific pairing recovery and read-only footer; browser asserts no log section. |
| DOG-04 | System Chromium wrapper points to missing executable; Playwright CDN denied downloads in this host. | Used official Chrome for Testing 151.0.7922.34 via Google storage, SHA-256 `3cfc2bd00d1bafcf8a68dc74c9c92bb7150ddc8d26ade948a776316e1cec4f14`. Correct TLS trust in isolated NSS, no `ignoreHTTPSErrors`. This is a test-environment finding, not AOK defect. |
| DOG-05 | Desktop package dogfood found an `Available` account badge even on a host without configured provider binaries/auth. It was recorded routing state, not live health. | Shared label changed to `Routing available` / `Có thể định tuyến`; real local Web browser case verifies exact label with provider binaries removed from disposable PATH. Provider list/health remains separate, no polling added. |

Desktop package dogfood found missing QtPy, installer syntax and lifecycle safety issues; see [package evidence](../desktop-distribution/README.md). Native client evidence is in [mobile companion](../mobile-companion/README.md). Tinydroid was considered after the cloud emulator failed to boot: its [upstream usage guide](https://github.com/zhinea/tinydroid/blob/ab0506220c1d3ee835b38126f0b605ec38f729d0/docs/usage.md) explicitly refuses containers/VM/WSL; this host reports `container-other`, x86-64, no KVM. It uses host Chromium for WebView, not the official Android system WebView. Its license limits business/integration use. No installation or bypass attempted; official emulator and hosted native verification remain the gate.

## Prompt book (reproducible self-dogfood)

1. **Lead**: “Using the approved AOK snapshot, implement a private, read-only companion using the same runtime. Preserve all local execution gates and do not deploy. Record actual test evidence, not screenshots of mocks.”
2. **BA / security**: “Define exact actor, selected project scope, TLS identity, pairing expiry/replay, errors and recovery. Deny unrelated project and mutating operations. No public bind, shared subscription credentials or bypass.”
3. **Dev**: “Implement minimal shared view behavior. Keep tests outside allowed scope and use actual AOK CLI in an isolated worktree for one planted UI regression; deterministic provider fixture only unless real authorized credentials exist.”
4. **QC**: “Test through real browser and trusted TLS, negative Host/Origin/cookie/route controls, incorrect code recovery, replay, state and file invariants, desktop + mobile viewport. Do not count a viewport as native.”
5. **Lead review**: “Inspect exact candidate result, independent source and test artifacts, native build receipts; identify BLOCKED gates and do not claim production readiness. Publish one reviewed PR, no ZIP export.”

Reproduce (Linux host with OpenSSL, certutil, Node, installed Playwright Chromium and uv):

```sh
uv sync --locked
uv run pytest -q tests/integration/test_companion.py tests/integration/test_webui.py tests/integration/test_desktop.py tests/integration/test_operator_entrypoints.py
uv run python scripts/companion_dogfood.py --output /tmp/aok-companion-evidence
```

To use a specific already verified Chrome binary, add `--chrome /path/to/chrome-headless-shell`.

## Verification Feature Map

The project index now resolves 13 features, 52 cases, seven explicitly blocked cases, including three new feature plans for private companion, native distribution and native mobile. Map entries are selection/binding only, not PASS verdicts.

## Combined package and Lead review

The integrated code snapshot `585f5df3c8bc017a9e00becfa2e480d6ea4d7144` was rebuilt as a real Linux package, 306,974,666 bytes; installed payload 11/11 checks passed, including QtWebEngine, real Web, MCP/SDK and relocation/removal. [Integrated package receipt](../desktop-distribution/integrated-linux-package-smoke.json). Later commits update docs and screenshots only. Native desktop component probe remains separate and is not a physical GUI claim.

Actual AOK branch review of the committed combined range returned **BLOCKED** for binary images and redaction. Independent inspection reviewed synthetic screenshots/icon and 11 redactor hits (password-field/variable, boolean parameter references, no actual fixed credential). Git diff check exit 0. See [lead review evidence](lead-review.json); do not rewrite or suppress the machine hold. A native hosted candidate must be independently reviewed; build receipt is not production approval.

## Remaining release gates

Native Android/iOS and desktop package build/install/use are reported in their separate artifacts. Browser success does not establish native UI or physical-device support. No live-provider inference, native Windows sandbox/agent execution, signed release/update channel, production remote runtime, or multi-device/team auth claims. Actual `aok doctor` on this host reported `BLOCKED_DEFAULT_VERIFICATION` and no default/strict sandbox backend. A host-provided Codex login probe is not proof of an authorized user provider account; no native inference was launched. The companion is a local-owner observer; avoid WAN publishing. The previous AOK dogfood 22 scenarios remain separate and are not replaced by this pilot.

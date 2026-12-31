# Provider CLI user journey and current product screenshots

## Actual verification (local Linux, installed candidate wheel)

- Built and installed the candidate wheel in a separate environment with locked dependencies.
  Installed-wheel migration/browser/CLI/MCP/SDK smoke: **11/11 checks passed**.
  The run was on the uncommitted follow-up to 41b865f; its final GitHub run is required.
- Direct real CLI `aok provider install codex --version 0.180.0` acquired the official
  199,672,769-byte release package in a **fresh private state directory**, verified the
  vendor release digest, extracted native helpers, checked version/help and activated.
  `aok provider use codex rust-v0.180.0` succeeded; `aok provider health codex --json`
  correctly returned NOT_AUTHENTICATED with the empty demo home. No vendor inference
  or live subscription authorization occurred. The older pre-inventory development
  fixture correctly failed closed; never repair receipts by inventing checksums.
  See [sanitized native evidence](provider-cli-native-linux.json).
- Two new user-surface E2E tests pass on the actual CLI: discovery without auth,
  noninteractive login denial, interactive PTY Claude/Codex fixture login into isolated
  accounts, doctor output, missing vendor guide, update ownership boundaries, and no
  legacy namespace. These use explicitly synthetic login implementations.
- [Prior hosted E2E run](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/52996209434/job/164090818272)
  on 41b865f: **109 passed** (CLI, MCP, actual browser, Web security/accessibility/visual gates).
  Native hosted acquisition Linux and macOS 2/2 passed. Standard tests also passed on all
  three runners, but installed-wheel probes failed because their script still used
  the removed runtime CLI namespace. Fixed in scripts/platform_smoke.py; exact-head CI pending.
- Local full QA attempt on restricted cloud: 54 passed, 27 failed, 27 setup errors, 1 skipped.
  The cloud does not expose Landlock/Seatbelt, so tests that require default verification
  returned REWORK, cascading into the review/browser fixture setup. Do not count this
  run as a PASS; do not change the production sandbox policy or official QA gate. The
  screenshot generator may explicitly use unconfined checks only in its fresh fake-agent
  demo when no backend is available. Full hosted QA remains mandatory.

## Screenshots

All current README screenshots were recaptured from the actual candidate wheel in a temporary
project (five real AOK lifecycle operations with fake agents). Terminal SVGs are real Rich/Textual
renderings; Web PNGs are real Chromium screenshots at desktop 1280px and phone 390px, not design
mock-ups or visual-regression baseline replacements. The capture asserts the review drawer is
loaded, no JavaScript exceptions and no phone page overflow. Visually inspected captures and
checked human-visible labels through the actual PTY. Auth and quota are synthetic demo data;
Web badges describe **recorded routing state**, not a fresh provider login probe. The empty
running queue and unavailable local sandbox are displayed honestly. Historical redesign comparison
images remain unchanged as historical evidence; the README uses only the newly captured views.

Reproduce with the installed AOK Python and the CI-pinned Playwright:
`scripts/screenshots.py docs/images --web`. No real HOME, login, or secrets are used.

| Screenshot | SHA-256 |
|---|---|
| [`cli-accounts.svg`](../images/cli-accounts.svg) | `318d610b0745ff12aedcce40d3fcd18f26c4a63391239b339b749a85f0da519f` |
| [`cli-doctor.svg`](../images/cli-doctor.svg) | `348a3dc61151047d77a45747a848793194dd73a04d83e5936a665a3ade80294f` |
| [`cli-list.svg`](../images/cli-list.svg) | `752a0efa37831c78ca50ff83ac7503b680c26eadac9ec0338467887292a1d536` |
| [`cli-provider-health.svg`](../images/cli-provider-health.svg) | `6b932f0c9f4f374c88edc053a0732e0ad269b1228d2b23a4f6f192e1ff73fd3a` |
| [`cli-provider.svg`](../images/cli-provider.svg) | `2c0df8e3447208ec841f62ff364d0745007cf8074b7763d35d1c49134b380155` |
| [`dashboard-account.svg`](../images/dashboard-account.svg) | `4e855755ac53e48f2bf0ebfb0bb53faaf0b52ee953ccc13b399edb8c6a8fef4a` |
| [`dashboard-actions.svg`](../images/dashboard-actions.svg) | `4298ba3aa34dc703c63e19bd2668105c010bc1cc07e97ffac2f248ca8d4a6d99` |
| [`dashboard-compact.svg`](../images/dashboard-compact.svg) | `fb6fa47b4f3c6f6300840abb96684b4df843081a23fd8cf295bb3a2b9345493d` |
| [`dashboard.svg`](../images/dashboard.svg) | `11111f81e22d0619edb7025cf5360c15b4ac56f82614b86af3778e38599d7af3` |
| [`web-accounts-dark.png`](../images/web-accounts-dark.png) | `33875f6e406e492ff54360d0b20ac379509f1d94e5494f65142952bd9ab157e5` |
| [`web-drawer-light.png`](../images/web-drawer-light.png) | `dc736b7512823ad3115e4a3c6eddee184918d3563133a7d31e520a850f4433d5` |
| [`web-mobile-light.png`](../images/web-mobile-light.png) | `95fac8b0af26cfad15460674cbb91b4a648a9d36a409cf9582ee7f4fa6587411` |
| [`web-overview-light.png`](../images/web-overview-light.png) | `23f1bcdb8bf97cecc91014d432bc668507d76842c221b16f6a341b7110a85b53` |

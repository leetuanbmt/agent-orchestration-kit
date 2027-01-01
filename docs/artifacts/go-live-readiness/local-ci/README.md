# Local Docker CI and CircleCI parity — 2027-01-01

## Actual Docker preflight (not hosted CI)

- Candidate `26aa2df9c927fb99310cd06925435c34e4846d6e`, exact Git tree
  `bb151c83b2fecfc98801e3ccc6f4afa510b8334c`. Isolated Mac QC checkout
  reconstructed from published PR #99 plus reviewed patch, compared by tree;
  the user's parent checkout and its untracked work were unchanged.
- OrbStack Docker 29.10.2, Linux ARM64; Ubuntu 24.04 probe confirmed the
  container's default profile denies user/mount namespace creation. Do not
  use privileged flags or weaken sandbox policy to make a test pass.
- Actual Python 3.12.16 container image `python:3.12-slim-bookworm`, manifest
  digest `sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`.
  2 CPU, 3 GiB RAM, 512 PID limit; read-only disposable checkout, non-root
  test execution, no forwarded provider credentials or Docker socket.
  `uv==0.13.15`, `uv sync --locked` installed 42 packages.
- Actual `scripts/check.sh` selected feature map, release preflight,
  Claude sandbox and platform installer tests: **67 passed in 23.44 s**.
  Container automatically removed; no hosted job or ref update.
  This is focused Linux ARM64 preflight, not full suite, x64 or native VM parity.

## CircleCI

The existing five-job PR shadow workflow omitted the native Windows desktop
session/operator checks and actual TLS browser preflight/dogfood added to
GitHub Actions. Commit `26aa2df` aligns those steps without adding duplicate
jobs. CircleCI CLI 1.23.0 validated the revised config in an isolated HOME
without a token; official Linux x64 archive SHA-256
`263a30dec51382018aec019ea0a67a0cb5b6bc263a4a9589a4422461ccdd6e99`.
Static parity confirmed exactly 13/13 explicit Windows test selectors, no extra/missing selectors, and ordered Chromium preflight, QA, and dogfood steps. This verifies configuration syntax and selector parity, not an actual hosted execution.
The published candidate has no CircleCI commit status. Native package
distribution, runtime provider and installed mobile jobs are not covered by
this shadow workflow. No hosted CircleCI parity or account entitlement claim.

CircleCI v1 [removed local job execution](https://circleci.com/docs/guides/toolkit/cli-migration-guide/).
Local Docker should run the same repo-owned commands directly, not a legacy
CircleCI emulation wrapper; native Linux confinement, Windows/macOS, Android
and iOS remain separate gates. Do not run both CI systems by default; replace
a gate only after measured actual parity and an approved credit budget.

See [local QC runbook](../../../qa/local-e2e.md).

## Full cloud check: environment blocker

Attempted the unmodified full standard suite on cloud source `69cf128`.
Stopped after multiple early failures rather than burning time on a known
unsupported environment. Diagnosed the actual first MCP lifecycle failing case
separately: it reached REWORK and persisted two attempt receipts with
`verify_sandbox auto: requested confinement is unavailable; the check was not run`.
This is evidence of a required verifier not running, not a product PASS and
not proof of a product regression. Full cloud and default Docker sandbox
parity remain BLOCKED. A supported Linux VM/native gate is still required.

PR #99 remains draft/open, base `develop` at `1266b04`, head `ac027e5`,
GitHub reports mergeable (no merge conflict, not CI-ready). CircleCI's project
dashboard redirects to login with a session-expired message; no hosted job
was started. Access and credit allocation must be verified before enabling
a CircleCI pipeline trigger.

## CircleCI project connection and cost control

Subsequent authenticated project setup verified that the existing GitHub OAuth
pipeline was receiving push events (including pipeline #43 at ac027e5), but
reported Not Run / no workflows; the config selected pull-request events, not
pushes. The approved CircleCI GitHub App is now scoped to this repository.
New pipeline `aok-pr-opt-in` uses the same repo and `.circleci/config.yml`,
with an enabled trigger only when the `run-ci` label is added to a PR.
It does not trigger on later pushes to an already-labeled PR. The prior OAuth
pipeline was preserved. Actual account allowance verified privately; no label,
new hosted pipeline run, push, upgrade or merge was authorized or executed.
Do not attach the label without explicit per-wave approval.

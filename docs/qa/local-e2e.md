# Local E2E workbench runbook

**Purpose:** a connected local machine is a QC station, not an implementation
worktree. Changes to product/source/rules are made in the authorized development
environment (cloud for the current AOK workflow). Keep the local operator's
active repository and running devices untouched. For AOK, the project root is
the existing checkout (for example `~/Development/agent-orchestration-kit`).
Put disposable candidates, device state, build caches, logs and screenshots
under its ignored `.workspace/` directory. Do not store credential homes,
pairing codes, raw password fields, or real customer data in evidence.

## 1. Establish exact candidate and isolate the checkout

```sh
cd /absolute/path/to/agent-orchestration-kit
mkdir -p .workspace
qc="$(mktemp -d "$PWD/.workspace/qc-android.XXXXXXXX")"
git clone --no-hardlinks --no-checkout "$PWD" "$qc/repo"
cd "$qc/repo"
git switch --detach <authorized-candidate-base>
# If the candidate was supplied as a patch, validate its SHA-256 and apply
# the reviewed patch into this separate checkout only.
# git -c user.name="AOK QC" -c user.email="qc@example.invalid" am /path/to/approved.patch
git rev-parse HEAD HEAD^{tree}
git status --short
uv sync --locked
```

The placeholder must be replaced by the exact identified commit. A transferred
candidate may have different commit metadata but must have the expected Git
tree SHA. Never use a user's dirty working copy, force checkout, or alter
parent tracked files. If no approved candidate is reachable, report BLOCKED;
do not push it merely to obtain a local test. If the workspace is on an older
checkout that lacks the ignore rule, use a nested QC-local ignore file; never
change the user's global ignore settings.

## 2. Cloud preflight and browser / CLI

Use the actual candidate and an isolated fixture. On a supported confinement
host run `scripts/check.sh` and relevant E2E nodes. For example:

```sh
QA_E2E=1 uv run pytest -q tests/qa/test_e2e_web.py::test_web_workflow \
  tests/qa/test_e2e_web.py::test_web_inbox_workbench \
  --basetemp="$qc/browser-state" --junitxml="$qc/browser-junit.xml"
uv run python scripts/screenshots.py "$qc/screens" --web
```

Set the pinned Playwright browser cache before installing and launching.
`uv run python scripts/companion_dogfood.py --preflight` verifies actual Chromium
launch within the isolated TLS HOME before running the real HTTPS dogfood:
`uv run python scripts/companion_dogfood.py --output "$qc/companion-evidence"`.
A missing confinement backend remains BLOCKED for production; only known
scripted disposable fixtures may explicitly opt out. Never count a skipped
test or unexecuted verifier as PASS. Current [runtime captures](../artifacts/documentation-backfill/README.md)
and [QA results](current-release-qc.md) are separately pinned.

## 2a. Docker Linux preflight (before creating or updating a PR)

Use an exact disposable checkout under `.workspace`, never the active
working directory. With Docker or OrbStack already running, this is the
actual pilot recipe (set `qc` and `tree` to the verified checkout and its
expected tree SHA first):

```bash
[[ "$tree" =~ ^[0-9a-f]{40}$ ]] && test "$(git -C "$qc/repo" rev-parse HEAD^{tree})" = "$tree" || exit 1
set -o pipefail
docker run --rm --cpus=2 --memory=3g --pids-limit=512 \
  --mount "type=bind,src=$qc/repo,dst=/candidate,readonly" \
  --env EXPECTED_TREE="$tree" \
  python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 \
  bash -eu -c '
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends git bubblewrap ca-certificates
    python -m pip install --quiet uv==0.13.15
    useradd --create-home --uid 1000 qc
    mkdir /work; cp -a /candidate/. /work/; chown -R qc:qc /work
    su -s /bin/bash qc -c "cd /work && test \$(git rev-parse HEAD^{tree}) = $EXPECTED_TREE && uv sync --locked && scripts/check.sh tests/integration/test_verification_map.py tests/unit/test_release_preflight.py tests/unit/test_claude_sandbox.py tests/integration/test_platform_installer.py"
  ' 2>&1 | tee "$qc/docker-preflight.log"
```

Only run with a disposable checkout containing no credential or user-data
files. No bind of host HOME, secrets, Docker socket or privileged mode.
Docker on Apple Silicon is Linux ARM64 rather than native macOS or CI x64;
default namespace restrictions may block strict verifier checks. Run remaining
tests on a supported VM/native host; never promote a focused Docker test to a
full CI PASS. Browser job additionally needs pinned Chromium, Node and TLS
preflight as described above. The [pilot record](../artifacts/go-live-readiness/local-ci/README.md)
documents results and CircleCI parity gaps.

## 3. Native Android on a connected Mac

Check current SDK/Java/Kotlin availability and official emulator acceleration
(`emulator -accel-check`). Use an **isolated disposable AVD** only, never a
personal phone or existing active AVD. For an Apple Silicon Mac use an
available compatible ARM64 system image; prefer the CI API 35 when installed,
otherwise record the actual API (the local pilot used API 36 ARM64 Google Play).
Native host GPU or supported renderer and an idle launcher must be verified
before the user journey; a system ANR is not an app result. Avoid new global
installs/settings unless necessary and approved. Linux without /dev/kvm or
a usable acceleration backend is not a supported native verification pass.

Use a new AVD and dedicated ADB port in the QC directory, e.g. set
`ANDROID_AVD_HOME="$qc/avds"`, `ANDROID_USER_HOME="$qc/android-user"` and an
unused `ANDROID_ADB_SERVER_PORT` / `ADB_SERVER_SOCKET`; check the device list
and verify only the disposable emulator is selected. Start the emulator
via the official SDK with `-accel on`, an unused emulator port, and no snapshot
reuse from personal devices. Retain emulator boot and driver in the same
long-lived shell. Choose the supported host GPU and record SDK/image/ABI;
require `sys.boot_completed=1`, stable foreground hierarchy and no system
ANR before the journey. Do not bypass device security or TLS.

From the exact disposable checkout, with the dedicated emulator already running:

```sh
export ANDROID_SERIAL=emulator-<dedicated-port>
export AOK="$qc/repo/.venv/bin/aok"
export AOK_MOBILE_EVIDENCE="$qc/evidence"
mobile/scripts/test-origin.sh
mobile/scripts/build-android.sh debug
python3 mobile/scripts/android-e2e.py
```

The script checks it is an emulator, seeds real AOK CLI/Git fixture projects,
builds a separate test-CA debug artifact, uses ADB reverse/localhost, verifies
negative TLS and pairing, exact selected tasks/workflow IDs, no remote mutation,
restart, and independent state invariants. It must uninstall only its own
disposable APK. Always terminate only the dedicated emulator and associated
ADB server; leave unrelated devices and processes running. Save sanitized
reports and pre-credential screenshots. Pairing diagnostics contain only
allowlisted error codes, observed length/equality metadata, tap acknowledgement
and elapsed time, never a token. No test-CA APK, private key or debug keystore
is distributed. For iOS simulator and native physical-device trust see
[Mobile README](../../mobile/README.md).

## 4. Verify before publishing

Check exact source/tree, target/API/ABI, commands, results, screenshots and
cleanup. Do not merge, publish a release, or rerun hosted CI without the
owner's approved scope. Record a new hypothesis before retrying a known failure.
Installed emulator localhost and iOS simulator outcomes are not proof of
private Wi-Fi physical-device onboarding, signing, or live model inference.
See [private-LAN release gate](../artifacts/go-live-readiness/hosted-ci-99/mobile-private-lan-gate.md).

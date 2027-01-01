# Guided workspace setup: installed Linux fixture QC

**Scope:** exact product source `180664f5d601e03594c22a48c8592dfb5209f28f`
(tree `d5da91a8739ece7e2bbdda8a2faeeb90830a98d5`), non-editable wheel,
SHA-256 `d8aed1005a88d0fdc7adc2acef63069a93141cf55234893f3b1b25a8d44757fa`.
Actual bare `aok` executable on 80×24 POSIX PTY, disposable Git project
and isolated HOME. Inputs and provider homes are synthetic; no provider authentication,
inference, real user credentials, native Windows or macOS execution in this receipt.

## Visual evidence

Actual Textual renders, not mockups. The 80×24 and 120×36 menu use flat text choices,
visible focus and inline help. The screenshots were taken before Apply; exact project and
fixture HOME remained unchanged. The directory input is a synthetic path.

- [Welcome 80×24](01-welcome.svg) / [Welcome 120×36](01-welcome-large.svg)
- [Account source](02-account-source.svg) / [Registered login](03-machine-login.svg)
- [Project account form](04-project-account.svg) / [Review before Apply](05-review-before-apply.svg)
- [Claude scoped-write/Bash-disabled consent](06-claude-permission-review.svg)

## Executed tests

**11/11 PASS, 58.59s**: installed bare executable, no source PYTHONPATH, no skips.
**4/4 PASS, 37.37s**: existing dashboard PTY regression with deliberate visible profile choice.
**7/7 PASS, 1.30s**: canonical authority, CLI mutation and abrupt migration recovery unit tests.
**554 PASS / 8 skipped / 0 failed, 73.77s**: full unit + relevant installer and configuration UI regression.
Skipped platform checks are not verified.
[Exact receipt and artifact hashes](receipt.json). [Installed PTY transcripts](pty-installed/)
contain compressed raw ANSI output and JSON event/exit receipts. One earlier RED installed
project path transcript is retained under [red](red/) to show the observed focus/paste
failure and correction; intermediate redundant successful transcripts were removed.

Reproduction from exact product source, in a disposable environment:

```bash
uv build --wheel --offline --out-dir /tmp/aok-wheel
UV_PROJECT_ENVIRONMENT=/tmp/aok-verified-wheel uv sync --locked --offline --no-install-project
uv pip install --python /tmp/aok-verified-wheel/bin/python --offline --no-deps /tmp/aok-wheel/*.whl
QA_E2E=1 AOK_ONBOARDING_INSTALLED=1 AOK_ONBOARDING_PTY_EVIDENCE=/tmp/aok-pty \
  /tmp/aok-verified-wheel/bin/python -m pytest -q tests/qa/test_e2e_onboarding_pty.py \
  --basetemp=/tmp/aok-pty-tests
```

The test fixture removes source PYTHONPATH and verifies that the actual child Python
imports `bridge` from its wheel's site-packages. No authentication or agent inference
runs through the wizard.

| Scenario | Expected and observed |
|---|---|
| Fresh project / inspect / cancel / restart / non-TTY | Bare executable opens actual guide; inspect and cancel write no project or registry bytes; relaunch opens wizard; non-TTY safely refuses interactive setup |
| Mouse | Actual Xterm SGR press/release on rendered Inspect and Cancel; project and fixture HOME remain byte-identical |
| Inherited provider sign-in | Visible binding and preview precede Apply; canonical settings only; dashboard reopens |
| Registered machine account | Existing named login reused, fixture auth file remains byte-identical; source path not copied into settings |
| Existing isolation home | Real bracketed paste of absolute external directory; registry reference only, no secret/path in YAML |
| Fresh isolation home | Blank directory field creates private 0700 auth home only on Apply, no auth file or provider call; new login reference persisted |
| Claude authority | Preview explicitly discloses scoped writes and Bash disabled; only then Apply enables scoped executor writes |
| Legacy split migration | Preview/cancel preserve original bytes; confirm writes one v2 settings file; backups match originals; sidecars retired; dashboard reopens |
| Concurrent config change | Stale Apply refused; independent owner settings preserved |
| Concurrent registry edit | Stale inherited sign-in plan refused; external registry bytes and project untouched |
| Existing v2 without profile | Setup preserves owner runtime; no reinstall of workspace adapters |
| Abrupt migration recovery | Real subprocess exit after registry write or after canonical settings write; retry reuses binding, mixed authority blocks until explicit backup restoration; no credential deletion |

Exact 122a baseline in restricted cloud had the same 14 workflow/cost failures as the
initial candidate in the execution workflow tests; those are not claimed PASS here.
Actual provider authentication/inference, native Windows/macOS and production release
require separately authorized and observed checks. **VERIFIED_FIXTURE** is not
a production-ready claim.

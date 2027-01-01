# AOK operator UI overhaul — actual Prompt Book

## Owner goal
"Chưa nâng cấp toàn diện về giao diện của web, cli và desktop như tôi từng yêu cầu." Prior requirements: real UI workflow/E2E, replace old images with actual new captures, practical CLI/TUI, macOS/Windows/Linux/Web, Python retained, provider-oriented installation and health, FDE/Lead, role artifacts and `.aok` project configuration. No merge main; local preflight before PR to preserve limited CI.

## Execution lanes
- Web: independently audit previously documented Web design vs actual runtime; capture baseline, redesign existing operator workspace, preserve host/session permissions; real browser E2E including read-only/errors and responsive.
- CLI/TUI: independently audit actual interactive PTY and CLI; improve discoverability, keyboard, width, state and recovery, preserve machine JSON and human-only safeguards; capture real before/after and tests.
- Desktop: audit actual local-only capability and primary-source implementation options; implement justified desktop launch/lifecycle, distinguish native shell against browser mode and platform constraints; no duplicated dependency or runtime.
- Coordinator: common acceptance contract, integrate preceding branch, review exact changes, local unit/integration/entrypoint E2E and visual evidence before opening one PR. No copied previous PASS or unverified native/model claim.

Baseline candidate local d283618, stacked from #93 local artifact layout and #92's single PTY test correction. Branch is local only; no CI triggered while parent PRs are being verified.

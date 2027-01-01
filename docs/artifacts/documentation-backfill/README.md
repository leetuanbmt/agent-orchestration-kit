# Documentation captures and currentness — 2027-01-01

All captures are real runtime fixture outputs from source commit
`2c81269df7b408c8881201e450d6bdd03d05a9f5`, tree
`32863d844615c2a8df17642d011e8f4e70f817c0`; the following documentation
commit only replaces active references and explains evidence scope.
No mockups, no user accounts, no real model inference, no release or visual
approval claim. Historical images under `docs/images/` remain unchanged.

- 19 actual captures: 15 Rich/Textual SVG and 4 Chromium screenshots from
  `scripts/screenshots.py <fresh-output> --web`. Actual CLI data, five tasks,
  disposable project/HOME, scripted provider; browser 153.0.8010.12 with
  explicit installed cache, no JS errors or mobile horizontal overflow.
  Local unsupported confinement used only the script's isolated fixture.
- Six additional actual browser captures of populated workflow and Inbox
  interaction from `test_web_workflow` and `test_web_inbox_workbench`:
  2/2 PASS in 36.90s. Separate checkout at identical product tree, explicit
  [fixture-only diagnostic patch](../go-live-readiness/fixture-only-diagnostic.patch)
  for the environment's unavailable sandbox; no product security change.
  Verify exact project/worktree/decision, stale approval denial and scope.
  These are not physical mobile captures.
- Native Desktop screenshot is the separate
  [actual QtWebEngine offscreen result](../go-live-readiness/linux-offscreen/desktop-offscreen-result.json),
  not a physical GUI. Native Android and iOS evidence is separate in
  [release QC](../go-live-readiness/README.md); no borrowed Web screenshots.

Run the capture script into a new ignored `.workspace/docs-captures-<id>`
directory; retain previous evidence. See [local E2E runbook](../../qa/local-e2e.md).
Do not promote visual automation to owner acceptance.

`SHA256SUMS` binds the actual deliverable screenshots.

SVG files have whitespace-only blank-line indentation normalized for Git; rendering content is unchanged.

## Documentation verification

- 300 relative references scanned across changed Markdown; no newly broken targets.
- All 25 screenshot hashes and 15 SVG XML files checked.
- Actual verification feature index and updated installation/mobile plans loaded,
  with no implicit execution or PASS.
- 67 focused tests passed (feature map, release preflight, Claude sandbox and
  platform installer); separately, the updated mapped commands returned an exact
  nine-node receipt with no skips. No additional hosted CI.

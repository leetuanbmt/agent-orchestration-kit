# UI/UX design specification

- Design ID / screen or component / REQ, US, DD and AC links: [ ]
- Users, devices/platforms, accessibility and localization requirements: [ ]
- Design source revision/digest and owner decision: [pending]
- User flow: navigation, entry/exit, back/cancel, focus and task completion: [ ]
- Wireframe/design asset reference, layout, typography, interaction and component states: [ ]

| Screen / state | Trigger + user role | UI controls and interaction | Expected visible output/state / error recovery | Source |
|---|---|---|---|---|
| [ ] | | | | |

Cover relevant loading, empty, offline, error, permission, denied, validation, confirmation, latency and recovery states. Keep mobile and web flows explicit; parity is behavior against the approved flow, not necessarily identical layouts.

## Senior design review (before implementation and again on the running product)

Do not start from a component library, a generated mockup, or an existing design as the truth. First establish the primary actor, top user decisions, information priority, context/authority, repeated operations and costly mistakes. Research 2–3 relevant product patterns for unfamiliar flows; compare their user-job fit, not their colors. Record the chosen direction and rejected alternative. Use the existing design system unless the evidence justifies a change.

| Dimension | Observable acceptance to define before design | Observed screen / issue / severity |
|---|---|---|
| Product comprehension | A new reviewer can identify where they are, what is happening, what requires them, and what they can safely do within one screen | |
| Information architecture | Primary workflow precedes supporting data; repeated work is low-friction; dense tables align data; drill-down keeps context | |
| Visual hierarchy | One dominant action per decision, legible type scale and spacing, restrained semantic color, consistent grouping and alignment; no decorative card/badge proliferation | |
| Interaction and feedback | Clear control affordance, keyboard focus, selected/disabled/loading/empty/error/offline/denied states, reversible navigation and safe confirmations | |
| Responsive/platform fit | Real compact, wide, landscape and resized surfaces with appropriate navigation and text wrapping; native conventions where relevant; no pretending browser viewport equals native | |
| Accessibility | Contrast, target sizes, focus order, keyboard/screen-reader labels, reflow, scale and localization; color is not the only state cue | |
| System consistency | Tokens, icons, components, visible copy and actual state semantics agree across screens; shared renderer and native chrome assessed separately | |

For product interfaces, start with the highest-frequency or highest-consequence job. Record its current steps, context switches, ambiguous decisions, and costly mistake; compare at least two mature products for the same job. Choose a testable product structure (not just a visual style), then implement a complete journey with actual runtime data and its failure/recovery path. Evaluate fewer unnecessary actions and context switches, exact task identity and visible evidence independently from aesthetic judgment. Treat a fixture as a fixture, not live user research. Methods adapted from Cuellar Design Skills (source: https://github.com/cuellarfr/design-skills/tree/027388174f1c1588a24c33a308f268f970f8a0fb) and Impeccable (source: https://github.com/pbakaus/impeccable/tree/9675a0585dc029209807bc9cf8ae61a3a0999ca2); do not install hooks or duplicate reviews merely because a reference uses them.

Use the above as a decision rubric, not a numerical taste score. Require screenshots from actual product execution with realistic deterministic data, both before and after when modifying an existing product. Compare the same viewport, theme, scenario and state. Include negative, empty, error, permission and long-text states where relevant. Inspect full screenshots and focused crops manually, independently of the implementer when the change is material. Record concrete visual observations and task comprehension, not “looks good”. A pixel regression check proves stability only; passing E2E or accessibility checks does not establish visual quality. The reviewer must identify a changed artifact/revision, actual screenshot path, expected/observed result, severity, and the remaining gaps. Material visual or usability findings prevent visual approval; absent native/device/independent evidence is NOT_RUN/BLOCKED, never approved by inference.

## Product design decision record (material UI work only)

Before implementation, complete this short record against the existing product and approved business flow. Do not assume the reference product's features/flows are requirements. Use real product screenshots, live UI, or source-backed component examples instead of a generated concept; record observed detail and link to the source. A reference may be provided by the owner. If it cannot be accessed, state the limitation rather than invent observations.

| Decision | Evidence and acceptance |
|---|---|
| Preserve | Accepted user job, task/state/permission/API behavior, platform constraints, existing design system |
| Diagnose | Concrete visual and interaction failures from actual current runtime; distinguish aesthetic, usability, and functional defects |
| Compare | One or more relevant actual product examples; what transfers (e.g., typography, component craft, density, hierarchy), what does not (e.g., its business flow, copy, data, provider capabilities) |
| Choose | One product-specific visual direction; rejected alternative and why; tangible typography, spacing, control shape, selection, focus and responsive rules |
| Prove | Same real task/viewport/state captured pre/post; actual user entries, validation, selected/filled, error, offline, pending, disabled and recovery states where applicable; no mocked happy path sold as a finished product |
| Review | Exact candidate and capture paths, specific critique, independent/owner disposition for material subjective criteria; unresolved visual findings are BLOCKED even if functional checks pass |

**Component craft negative controls.** Examine rendered inputs, selects, radio/segmented choices, checkboxes, dialogs, lists, tables, menus, buttons and errors at their actual size. Identify raw browser/default widget styling and inconsistent visual weights; use the project's approved component system with explicit selected, hover, focus, invalid, disabled and loading treatments. Keep real labels, keyboard and screen-reader semantics, contrast and reachable controls. Avoid generic card stacks, demo text, fake features, artificially empty layouts or cosmetic swaps that change neither product comprehension nor interaction. Flat does not mean inaccessible: functional focus/input cues may be necessary. Do not blindly apply a consumer application's colors or navigation to an engineering product. For routine minor UI fixes, apply proportionate focused verification without this full record.

## Independent visual auditor (material redesign or owner rejection)

Give a fresh read-only reviewer the approved product brief, exact runtime screenshots with surface/theme/state, and relevant reference observations. Do not give the implementation agent's visual verdict as evidence or ask the reviewer to fix while judging. Require image-capable review; otherwise visual judgment is BLOCKED. Start with a three-second impression (purpose, first focus, competing actions), then examine hierarchy and flow, component craft and states, cross-screen consistency, platform/accessibility fit, and counterevidence. For each real finding identify the visible artifact/location, Before (observed), After (specific change and observable acceptance), Why (user impact and relevant guideline), severity and confidence. Report the strongest findings; distinguish static screenshot observations from actual runtime measurements. No numeric taste score or minimum finding quota. Use a separate reviewer only for material work/owner rejection; no duplicated LLM review loops.

Reference methods (select only applicable): Review-ui-design, pinned https://github.com/guoxuyee-create/Review-ui-design/tree/2497fab8f570c0f7f4f36ec4ef50185e33b085be (read-only critique); DesignLint, pinned https://github.com/rgranet/designlint-skill/tree/4702b6c4e0c10a8150967bb6d0c0b51b1b0482e4 (user/context and keep/discard/add; do not impose font bans); Vercel Web Interface Guidelines for mechanical web UI code audit, not visual taste.

**Native-specific work:** write an independent product design brief per platform using the product's actual capabilities and native HIG / Material guidance. Identify the mobile user job and context; rank content/actions, choose platform-native controls and navigation, define compact and expanded arrangements (reveal, not stretch), accessibility and lifecycle/recovery. Don't turn desktop information architecture into mobile WebView or treat responsive captures as native tests. iOS reference https://github.com/tn/ios-interface-design/tree/ea3c342b8cb58abe3258e88b0321eed4674a6f5d; Android design judgment research reference https://github.com/charliesbot/android-design/tree/45ff8e0b0e0bd84e76e2f8085a49ee4d22b685aa (license not confirmed, do not vendor; use official platform guidance). No new backend capabilities or UI controls without product requirements. Use actual native builds and platform driver evidence; report missing simulator/device explicitly.

## Design–implementation verification

| Scenario / TC ID | Platform, viewport, data | Approved expectation and asset/version | Observed behavior / screenshot & build | Verdict |
|---|---|---|---|---|
| [ ] | | | not run | NOT_RUN |

Test the actual user journey with interactions and state effects; compare against authorized design assets and business behavior, not arbitrary screenshots or generated design alone. Record visual and behavioral discrepancies, accessibility checks and unresolved decisions.

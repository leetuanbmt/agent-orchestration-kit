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

For product interfaces, start with the highest-frequency or highest-consequence job. Record its current steps, context switches, ambiguous decisions, and costly mistake; compare at least two mature products for the same job. Choose a testable product structure (not just a visual style), then implement a complete journey with actual runtime data and its failure/recovery path. Evaluate fewer unnecessary actions and context switches, exact task identity and visible evidence independently from aesthetic judgment. Treat a fixture as a fixture, not live user research. Methods adapted from [Cuellar Design Skills](https://github.com/cuellarfr/design-skills/tree/027388174f1c1588a24c33a308f268f970f8a0fb) and [Impeccable](https://github.com/pbakaus/impeccable/tree/9675a0585dc029209807bc9cf8ae61a3a0999ca2); do not install hooks or duplicate reviews merely because a reference uses them.

Use the above as a decision rubric, not a numerical taste score. Require screenshots from actual product execution with realistic deterministic data, both before and after when modifying an existing product. Compare the same viewport, theme, scenario and state. Include negative, empty, error, permission and long-text states where relevant. Inspect full screenshots and focused crops manually, independently of the implementer when the change is material. Record concrete visual observations and task comprehension, not “looks good”. A pixel regression check proves stability only; passing E2E or accessibility checks does not establish visual quality. The reviewer must identify a changed artifact/revision, actual screenshot path, expected/observed result, severity, and the remaining gaps. Material visual or usability findings prevent visual approval; absent native/device/independent evidence is NOT_RUN/BLOCKED, never approved by inference.

## Design–implementation verification

| Scenario / TC ID | Platform, viewport, data | Approved expectation and asset/version | Observed behavior / screenshot & build | Verdict |
|---|---|---|---|---|
| [ ] | | | not run | NOT_RUN |

Test the actual user journey with interactions and state effects; compare against authorized design assets and business behavior, not arbitrary screenshots or generated design alone. Record visual and behavioral discrepancies, accessibility checks and unresolved decisions.

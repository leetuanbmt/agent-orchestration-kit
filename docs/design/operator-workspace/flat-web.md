# Flat operator workbench: Web and shared Desktop surface

## Decision

The previous version delivered real features but the user rejected the styling as generic, AI-generated-looking. Keep that verified functionality and use the same product hierarchy as a mature engineering workbench: navigation rail and narrow command bar, explicit scope and action authority, a simple next-action strip, dense lists, semantic task status, and an evidence inspector. Use a neutral continuous canvas rather than nested card surfaces. Color belongs to focus, selection, actual status, and the primary action. Separators organize records; no decorative outlines, gradients, giant headings or rounded panel chrome. Keep inputs visibly actionable, keyboard focus, long text, and readable stacking at phone/tablet widths.

## Source-backed research (before implementation)

- **poteto/noodle**, upstream commit [82d2921](https://github.com/poteto/noodle/tree/82d2921c52370f23f29086de81ccfb600939c037) (source archive inspected; [MIT license](https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/LICENSE)). [app.css lines 91–125](https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/ui/src/app.css#L91-L125) enforce a square base system and focus rings, [noodle.css lines 34–105](https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/ui/src/noodle.css#L34-L105) specify compact rail/status typography, [Dashboard.tsx lines 140–209](https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/ui/src/components/Dashboard.tsx#L140-L209) lay out a session table, and [AppLayout.tsx line 7](https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/ui/src/components/AppLayout.tsx#L7) uses work area plus inspector. License SHA-256 `bc957ca6bee02792566a1a028d105e02e247c6e77cf057061674273da77b200e`. These patterns support row density and selective accent; do not adopt its stack, copy its CSS, or import runtime authority.
- **GitHub Desktop**, exact MIT commit [729d4d7](https://github.com/desktop/desktop/tree/729d4d751cf51ec4db69a34717781896ef3c3b05), [license](https://github.com/desktop/desktop/blob/729d4d751cf51ec4db69a34717781896ef3c3b05/LICENSE) Git blob `68afe6febb3f4ab2155b436e2e5a43f62399388b`. Actual [changes list SCSS](https://github.com/desktop/desktop/blob/729d4d751cf51ec4db69a34717781896ef3c3b05/app/styles/ui/changes/_changes-list.scss#L8-L34) blob `2b95dc85ee8f1272f4874c54977ddb388e030b69` organizes flex regions with a narrow header, while [repository list SCSS](https://github.com/desktop/desktop/blob/729d4d751cf51ec4db69a34717781896ef3c3b05/app/styles/ui/_repository-list.scss#L16-L59) blob `655e21870ea5f641b6ed614d82a498f0f023c366` aligns names/icons and handles long names without large cards. [Variables SCSS](https://github.com/desktop/desktop/blob/729d4d751cf51ec4db69a34717781896ef3c3b05/app/styles/_variables.scss#L17-L89) blob `d78c28554d8adebe3fb37a103543ea511b717905` separates utility typography and buttons. AOK borrows layout principles, not literal source or assets.

Both references are static source comparison, not upstream runtime benchmarking. The earlier pinned AO/Prefect workflow and authority research remains separately documented; this iteration is visual hierarchy, not new architecture.

## Implemented contract

| Surface | Design choice |
|---|---|
| Navigation and scope | 224px neutral rail with graphite and light-neutral themes; compact 48px Inbox toolbar, 72px elsewhere on wide screens; 56px compact header elsewhere, explicit scope toolbar, accessible menu and touch targets. |
| Home | One next-action strip with clear primary control; summary strip; ranked queue on the left and active work/provider health on the right at ≥1200px; stack on smaller screens. Worktree table below. |
| Tasks and Board | Quiet table, restrained row hover, compact columns, board lanes separated structurally rather than decorative card panels. |
| Accounts | Provider handoffs remain actual copied commands. Rows group identity/status/error, usage and runtime capacity without changing account/permission data. |
| Workflows and Settings | Real workflow steps in flat rows; settings sections with command handoffs, no ornamental panels. |
| Task inspector | Evidence before action; clear task title and checkout/state, neutral read-only notice, flat command surface, attributed agent report and distinct native review controls. No permission expansion; overlay regression masks must not obscure verification. |

No endpoint, dependency, action authority, security check, or provider lifecycle was changed. Existing EN/VI and permission/recovery behavior retained. The detailed before/after evidence lives in `docs/artifacts/flat-ui/web`.

The earlier rejected [senior design review](../../artifacts/senior-design-review/README.md) and
[engineering workbench proposal](../../artifacts/engineering-workbench-visual/README.md) remain historical.
Current actual captures are in [documentation backfill](../../artifacts/documentation-backfill/README.md);
15/15 Linux comparisons passed on the reviewed UI candidate. The owner visual gate remains open.

The [Orca-informed flat candidate](../../artifacts/orca-informed-flat-ui/README.md) is presentation-only and keeps AOK workflows. On wide Inbox only, the existing 224px navigation rail becomes a 54px icon rail, with the project list integrated into the task explorer.

Form controls use the [Sonora-informed component contract](../../artifacts/sonora-informed-form-components/README.md): filled, rounded input and selection surfaces, visible accessible focus/validation, native semantics, and a primary CTA. No copied business workflow.

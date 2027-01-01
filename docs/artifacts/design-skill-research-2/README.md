# Additional Product Design and Visual Auditor skill research — 2027-01-01

Owner rejected several runtime-rendered AOK visual candidates. Final Sonora-informed form
candidate 96dd94a passed actual functional/accessibility checks but was still rejected at
18:44 ICT. This is evidence of insufficient product/visual judgment, not a reason to silently
equate implementation tests with visual approval. At 18:47 ICT owner explicitly requested
a separate subagent review. Research is read-only, no external skill install or script execution.

## Source-backed shortlist

| Skill (pinned upstream) | Source/license | What is useful for AOK | What not to adopt |
|---|---|---|---|
| [Review-ui-design](https://github.com/guoxuyee-create/Review-ui-design/tree/2497fab8f570c0f7f4f36ec4ef50185e33b085be) | MIT; [SKILL.md](https://github.com/guoxuyee-create/Review-ui-design/blob/2497fab8f570c0f7f4f36ec4ef50185e33b085be/SKILL.md), blob d9df9e9f03328b13defbfbb766a3b4296bb7851e | **First choice independent visual review.** Read-only, first impression then task structure/details/counterevidence; six perspectives; claim-level evidence/confidence and 3–5 meaningful findings; no fabricated overall score; explicitly distinguish screenshot vs runtime/native evidence. | Do not copy default language, report length, Figma workflow or generate markup diagrams unnecessarily. |
| [DesignLint](https://github.com/rgranet/designlint-skill/tree/4702b6c4e0c10a8150967bb6d0c0b51b1b0482e4) | MIT; [SKILL.md](https://github.com/rgranet/designlint-skill/blob/4702b6c4e0c10a8150967bb6d0c0b51b1b0482e4/SKILL.md), blob 8375633ceab0ad3a44a12662bd900d3a56f10457 | Pre-design deliberate product decisions: user context, creative tension, keep/discard/add from references; create vs audit modes. Audit generic UI/UX before code. | The rigid banned system fonts/palettes, forced novelty, 5–6 archetype reads and code comments don't fit native/product constraints or token budget. Use decisions, not arbitrary bans. |
| [iOS Interface Design](https://github.com/tn/ios-interface-design/tree/ea3c342b8cb58abe3258e88b0321eed4674a6f5d) | MIT; [SKILL.md](https://github.com/tn/ios-interface-design/blob/ea3c342b8cb58abe3258e88b0321eed4674a6f5d/SKILL.md), blob 74fa2da4bc33ebd887f58a98d4f94a530454ba5c | **Native iOS selection.** UIKit/SwiftUI, visual direction and optical details, actual platform semantics, flows and states, progressive reference loading. Fits current Swift UIKit/iOS 15 constraints. | No false native claims from web, no needless new stack, no default custom fonts, no unnecessary approval per minor edit. |
| [Android Design](https://github.com/charliesbot/android-design/tree/45ff8e0b0e0bd84e76e2f8085a49ee4d22b685aa) | Repository license not declared. [android-design](https://github.com/charliesbot/android-design/blob/45ff8e0b0e0bd84e76e2f8085a49ee4d22b685aa/plugin/skills/android-design/SKILL.md), blob f49af052c0f9238658a09c3aa421faa2878f6174; [explore](https://github.com/charliesbot/android-design/blob/45ff8e0b0e0bd84e76e2f8085a49ee4d22b685aa/plugin/skills/android-design-explore/SKILL.md), blob e73caf4d8f234ad7db20398d3f46b3ce2a8cc665 | **Native Android design reference only.** Emphasis/accent budgets, adaptive reveal-not-stretch, real native touch/semantics, bounded exploration and native renders. | No vendor files or binary previewer absent confirmed licensing/trust; no force experimental APIs. Consult official Material/platform docs for implementation. |
| [Vercel Web Interface Guidelines](https://github.com/vercel-labs/agent-skills/tree/18e8440f8e9eebe072fe1617bf19af957e942a97/skills/web-design-guidelines) | Repo license not declared in metadata. [SKILL](https://github.com/vercel-labs/agent-skills/blob/18e8440f8e9eebe072fe1617bf19af957e942a97/skills/web-design-guidelines/SKILL.md) blob 6e67f6e080d104973fe89a7903464c74d980edca; upstream rules snapshot 434b7f91364665f2f733b310ec54809bf8f37937 | Targeted web implementation review for forms, keyboard, semantic labels, controls, state, responsiveness. | Code compliance is not taste or user-job proof. Reference only unless license confirmed. |
| [Humbleteam design-review](https://github.com/humbleteam/design-review/tree/dbd2b6a06a4a00d3041333404703208123d45d07) | MIT. | Before / After / Why: specific observed fact, shippable change, source-backed rationale. | Do not import numerical ship-readiness score or forced polish issues. |
| [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/tree/c5bf3c9af7498dd38ffc0cf74b3c244208d42ea6) | MIT. [SKILL](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/blob/c5bf3c9af7498dd38ffc0cf74b3c244208d42ea6/.claude/skills/ui-ux-pro-max/SKILL.md) | Searchable specific design guidance and cross-stack anti-patterns; can answer narrow component questions. | Large style/palette library is not a product understanding oracle; no whole-bundle installation, no preset-driven redesign. |
| [Google Stitch: extract-design-md](https://github.com/google-labs-code/stitch-skills/tree/5f0a59a4b58fd4e1eac60b95447bfb8005412902) | Apache-2.0. [SKILL](https://github.com/google-labs-code/stitch-skills/blob/5f0a59a4b58fd4e1eac60b95447bfb8005412902/plugins/stitch-design/skills/extract-design-md/SKILL.md) | Extract existing source tokens and component conventions instead of regenerating style from scratch. | Do not upload code/assets to Stitch, run external scripts or treat static extraction as actual visual quality. |

## Adoption decision

Separate **design decision**, **implementation**, **visual audit**, and **functional verification**
for material UI work. One executor by default, one independent read-only visual reviewer on
material redesigns or repeated owner rejection. Give reviewer product brief, exact runtime
captures, applicable reference constraints, but not implementation agent's verdict. Reviewer
records first impression before source; no scoring as a gate, 3–5 strongest actual findings,
explicit visual evidence and limitations. Use the platform-native reference only when needed.
Maintain one scoped reference rather than global duplicated skills. Existing user workflows,
permission boundaries and test gates remain intact. No new provider dependency or automatic
external skill install.

## Actual failure hypothesis and scope

The repeated fixes captured and exercised one Inbox/Decision journey. They did not establish
a product-wide, owner-approved visual language across every view, independently assess the
candidate, or prove native mobile UI. Sonora supplied a concrete form component reference;
Orca supplied visual organization, not feature requirements. The independent reviewer is
asked to identify remaining specific design findings before further visual edits. Owner
rejection is definitive Visual BLOCKED; no test or subjective agent score can override it.

Native product design has its own separate brief: [mobile product design](../../design/native-companion-product-design.md).

Host-export and link validation 5/5 local PASS. This validates artifact distribution, not
semantic design capability. Existing TLS companion API contract 3/3 PASS; native UI execution
still unavailable. The user rejected the 96dd94a form candidate. Independent visual review
completed: [findings](visual-audit.md).

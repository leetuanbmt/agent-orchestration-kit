# Sonora-informed form components and recurring AI design failure — 2027-01-01

## Owner feedback and root cause

Owner feedback at 18:36 ICT: form input looked like an interface from the 2000s; reference
the design thinking of Sonora. At 18:39 ICT the owner identified a recurring AI-code problem:
agents generate things that look like mockups without product design thinking.

Concrete evidence from the rejected AOK candidate: tiny browser-native radio circles, a wide
generic notes rectangle with a resize grip and a small submit button, despite otherwise flat
navigation and correct real workflow. Previous E2E and pixel tests were not evidence of craft.
A generic instruction to render a flat design did not require inspection of individual actual
components. The user must not have to discover the same failure after every generation.

## Direct Sonora reference (no copying product features)

- [Public Sonora application](https://angular-5facb.web.app/music/#/home): actual live page
  viewed at 1363 × 936. Rounded filled search bar, restrained active controls, clear primary action.
- [Settings](https://angular-5facb.web.app/music/#/settings): actual theme segmented selection
  with three labeled choices and compact grouped controls.
- [Sign-in form](https://angular-5facb.web.app/music/#/sign-in): actual public form UI inspected
  without entering credentials, submitting, signing in, or playing media. The form has a bounded
  width, generous filled rounded fields, short copy, full-width primary action and quiet secondary
  actions. No Sonora source, font, palette, image, music, authentication or media flow was copied.

Transfer the form design principles to AOK, not its functionality or consumer brand. AOK keeps its
existing review choices (approve/rework/block), mandatory notes, exact checkout, pending and
offline behavior, resume/fresh-session confirmation and cancellation reason. No API, permission,
provider runtime, native platform or state changes. Use AOK's own neutral palette/accent.
Native radio inputs remain the real accessible controls underneath a filled segmented presentation,
with exclusive selection, visible focus, keyboard arrows and check mark. Textarea stays labeled,
required and bounded, with helpful placeholder, filled radius and scrolling. Form has a full-width
44 px primary action, quiet danger text and responsive touch targets. The user can still type,
navigate and submit exactly the same AOK task.

## Evidence

- [Before: raw radio/form](screens/before-decision-dark.png)
- [After: selected decision and functional keyboard outline](screens/decision-dark-keyboard-focus.png)
- [After: mobile, selected radio and filled notes](screens/decision-phone-selected.png)

Actual AOK browser runtime on two disposable real Git product fixtures (inventory reservation /
delivery refund) with independent Python checks, scripted provider. No live inference or installed
native device claim. A focus outline is a necessary functional accessibility cue, not decorative
border. Form visual approval remains an owner decision.

## Reusable design quality correction

Strengthened the existing task-scoped UI/UX skill reference; no new global skill or agent, no
mandatory extra context for non-UI tasks. A material UI task now calls for a Product Design
Decision Record: preserve actual business flow/permissions, diagnose current runtime, compare
observed actual product components, choose a coherent direction, prove the exact real user
journey including component states, and separately record independent/owner visual disposition.
The reference cannot invent new product requirements. The project-local verification skill
requires actual component states and observable visual discrepancies rather than self-graded
mockups. An objective form check verifies real control height, padding, labels, native radio
semantics, keyboard selection, per-task draft isolation and real action outcome.

This is an instruction/artifact and verification-suite improvement, **not a new hard runtime
human-approval gate or proof of model design competence**. Existing task scope, review and
human authorization gates remain authoritative. Technical PASS does not imply Visual PASS.

## Verification result

- Final candidate 4/4 actual browser suites: Inbox real business fixture, complete axe sweep,
  actual review/cancel and explicit fresh-session recovery. Inbox validates native radio keyboard
  selection, 44 px filled control targets, required notes and placeholder, isolated draft state,
  stale review failure, valid approval and responsive scope.
- Previous form candidate 4/4 action/fresh-session/operator offline/target-size scenarios passed.
  Final verification reran action and fresh-session on the exact updated forms.
- 27/28 template/verification-map checks originally passed; one earlier external Markdown URL
  violated the relative-link catalog invariant. Replaced the Markdown links with pinned plain source
  references without removing evidence. Focused catalog and Codex export parity rerun 2/2 PASS.
  All counts overlap; no claim of unique test total or multi-model design competence.
- Native device app remains a distinct product design problem; browser phone renders are not
  native mobile. No hosted CI, push or merge. Visual acceptance remains pending.

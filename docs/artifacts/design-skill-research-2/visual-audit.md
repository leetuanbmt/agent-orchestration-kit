# Independent Visual Auditor findings

Owner explicitly requested a separate reviewer, after local E2E. A fresh read-only reviewer
received actual runtime screenshot paths and AOK product constraints, not the implementation
agent's PASS claims. The reviewer visually inspected form/queue/evidence/blocked/phone
captures and then relevant CSS/JS. Conclusion: flat components improved, but professional
engineering-workbench quality not yet attained. No numeric score, no PASS.

| ID | Priority | Observed evidence | Acceptable remediation |
|---|---|---|---|
| VA-01 | HIGH | Desktop Decision places recorded evidence far right and quiet; saturated generic Submit review dominates. Instruction references Next step on different tab. Phone decision lacks direct evidence affordance. | Show recorded check/scope evidence next to the decision and exact checkout, explicit navigable Evidence affordance, CTA label matching chosen outcome. No default selection or altered authorization. |
| VA-02 | HIGH | In blocked security capture the protected .env violation is isolated on right, while completed agent report is prominent and may be misread. | Prioritize BLOCKED/scope violations/no verification above agent report; preserve raw attributed claim and existing command; do not fabricate a failed check. |
| VA-03 | MEDIUM | Same-weight labels, oversized command textarea with resize grip, large attempt key/value layout in Activity. | Compact typography and aligned existing evidence records; read-only command without resize grip, accessible copy. |
| VA-04 | MEDIUM | Loaded queue says 9 but only 7 are initially visible; independent scroll exists, but insufficient continuation cue. | Truthful scroll affordance and reachable projects at volume, not another scroll container; verify 9 items and project switching. |
| VA-05 | MEDIUM | Responsive phone screenshot wastes first ~200px on long checkout path; 7-step workflow wraps into disconnected lines, long command and tests below. | Compact header with exact identity and full path accessible, concise current stage plus expandable full lifecycle, mobile information priorities. Browser viewport is NOT native; separate native app brief remains required. |

Reviewer noted uncertainty about scroll affordance from screenshot alone, then verified
existing list overflow/max-height in CSS. This is a usability cue issue, not missing tasks.
No default approval bug alleged; current choice is draft-based and backend rejects invalid
or stale decision. No runtime or actual native verification claimed by visual reviewer.

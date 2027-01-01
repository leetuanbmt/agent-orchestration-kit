# Frontend common standards

- Scope, supported platforms/viewports, framework choices and project conventions, owner, exact version: [ ]
- Structure/module boundaries, naming, reusable components/design tokens, routing, localization and accessible interaction: [ ]
- Typed API/data contracts, state ownership, cache/reconciliation, account/tenant scope, stale/out-of-order response handling: [ ]
- Loading/empty/error/partial/offline/permission/expired session states; user feedback and recovery without false success: [ ]
- Error matrix linked to the API contract (HTTP status + stable code → behavior/message, retry policy, refresh/re-auth as applicable). Do not branch on message strings.
- Mutation request identity across timeout/response loss/restart; explicit reconciliation and duplicate effects prevented: [ ]
- Trust boundaries: validation and output encoding, token handling, log/analytics privacy, external links, permission requests and access controls: [ ]
- Measurable rendering/network/resource budgets; platform lifecycle, keyboard/focus/zoom, responsive layout and recovery: [ ]
- Unit/widget/component, contract, integration, browser and device E2E strategy; real device limitations and accepted defects: [ ]
- Links to UI design, API revision, RTM, module/task plans, actual evidence and release gates: [ ]

Use only relevant sections for web, mobile or desktop; preserve existing conventions. Describe actual supported behavior separately from target standards. A responsive browser is not native device evidence.

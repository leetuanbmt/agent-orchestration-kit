# API contract / compatibility and error catalog

- Service/module, API revision, base path/transport, environments, consumers, authority and source/AC/RTM references: [ ]
- Authentication scheme, authorization/tenant scoping, request/response media type, headers, pagination/sort, identifiers and formats, size/rate/time limits, deprecation/version policy: [ ]

| Operation ID / method + path | Auth/permission | Path/query/header/body schema and validation | Success status/schema/example | Documented errors and side effects | AC / test / evidence |
|---|---|---|---|---|---|
| API-001 / [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

For API-bearing projects keep a machine-readable contract (e.g. OpenAPI) where applicable. Validate schema/references and run contract tests against actual implementation. Specify request and response examples, nullable/optional fields, units, constraints and unknown-field policy. Reuse existing project schemas/error envelopes.

## Shared error catalog

| Status/class | Meaning / stable application code | Client behavior, retry or re-auth | Implemented / target / N/A | Test and evidence |
|---|---|---|---|---|
| 400 | Malformed/invalid request | Correct input; no blind retry | [ ] | [ ] |
| 401 | Authentication absent or invalid | Supported login/re-auth; do not infer permission | [ ] | [ ] |
| 403 | Authenticated caller not authorized | Deny; recover only via legitimate authorization | [ ] | [ ] |
| 404 | Resource not found or intentionally undisclosed | Explain missing resource in approved scope | [ ] | [ ] |
| 405 | Unsupported method; appropriate Allow header | Correct method | [ ] | [ ] |
| 409 | State/version/idempotency conflict | Reconcile and re-evaluate before new action | [ ] | [ ] |
| 413 / 415 | Payload too large / unsupported media | Correct input; no blind retry | [ ] | [ ] |
| 422 | Semantically invalid content, if adopted | Correct fields against contract | [ ] | [ ] |
| 429 | Rate limit, if implemented | Bounded backoff and Retry-After if supplied | [ ] | [ ] |
| 500 / 502 / 503 / 504 | Internal/upstream/unavailable/timeout | Preserve operation identity; retry only when safe | [ ] | [ ] |

These are review prompts, not claims of implemented endpoints or required HTTP codes for every project. Document actual statuses/codes and each production target gap. A local unauthenticated fixture does not implement 401/403 merely by having a cross-account data check. Include error schemas, stable code, correlation/sanitized detail, what never mutates, and test negative/boundary/timeout/restart cases. Never return credentials or traces.

## Mutations / recovery

- Exact idempotency key scope, retention, canonical request and conflict behavior: [ ]
- Unknown committed outcome after disconnect/timeout: authoritative receipt/reconciliation, safe replay of same operation only; no duplicated side effect: [ ]
- Concurrency/version checks, race handling, client retry policy, upstream failure, rollback/compensation: [ ]
- Contract drift and compatibility checks, tested revision, independent runtime evidence and unresolved gap: [ ]

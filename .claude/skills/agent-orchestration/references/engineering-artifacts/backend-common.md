# Backend common standards

- Scope, architecture/service boundaries, naming, framework/version, configuration and dependency policy: [ ]
- Domain data types, ownership/tenant boundaries, invariants, transactions/concurrency/idempotency, migrations, backup/restore: [ ]
- Authentication/authorization per endpoint, input validation, resource/time limits, CORS/transport, secrets, least privilege and privacy: [ ]
- HTTP/RPC/message contract, stable error taxonomy/status, correlation, compatibility/version policy and response schemas; link [API contract](api-contract.md) when applicable: [ ]
- External effects: timeout and ambiguous response, durable operation identity, outbox/reconciliation/compensation if justified, retry/backoff policy and no duplicate financial or irreversible effects: [ ]
- Observability: structured events, correlation, redaction, metrics/alerts, operational audit and failure visibility; no secrets in logs: [ ]
- Performance, capacity, dependency failure, queue/backpressure, graceful shutdown and recovery objectives with measured verification: [ ]
- Unit/integration/contract/negative/concurrency/recovery/stress/security tests and release/rollback criteria: [ ]
- Actual implementation and verification evidence vs target or blocked requirements, unresolved risks and owner: [ ]

For a non-service project select only applicable interfaces and failure modes. Avoid forcing a microservice architecture, stack or infrastructure on existing code.

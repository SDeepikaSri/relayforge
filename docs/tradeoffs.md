# RelayForge — Architectural Decisions and Trade-offs

**Project:** RelayForge  
**Version:** 0.1.0  
**Status:** Initial Design  
**Date:** December 3, 2026

---

## 1. Purpose

This document records the important architectural and technology decisions made during the development of RelayForge.

Each decision includes:

- The problem being addressed.
- The selected approach.
- Alternatives considered.
- Reasons for the selection.
- Advantages and disadvantages.
- Conditions under which the decision may be revisited.

These decisions will be reviewed as the application evolves.

---

## ADR-001: Use FastAPI for Backend Development

**Decision:** Use FastAPI as the primary REST API framework.

### Problem

RelayForge requires an HTTP API for organization management, event ingestion, endpoint registration, and delivery monitoring.

### Alternatives Considered

- FastAPI
- Flask
- Django REST Framework

### Reason for Selection

FastAPI provides:

- Automatic request validation through Pydantic.
- Automatic OpenAPI documentation.
- Dependency injection.
- Asynchronous request handling.
- Strong Python type annotation support.

It allows the application to maintain clear API boundaries without introducing the additional complexity of a full-stack framework.

### Trade-offs

**Advantages:**
- Lightweight and modular.
- Built-in API documentation.
- Convenient validation.
- Supports asynchronous endpoints.

**Disadvantages:**
- Requires separate choices for ORM, migrations, authentication, and other infrastructure.
- Asynchronous execution does not automatically make blocking database operations non-blocking.

### Revisit When

The application requires a different framework due to team conventions, built-in administrative requirements, or architectural changes.

---

## ADR-002: Use PostgreSQL as the Primary Database

**Decision:** Use PostgreSQL for persistent application data and initial queue management.

### Problem

RelayForge requires durable storage for events, endpoints, delivery jobs, and delivery history.

It also needs transaction support and concurrency control for multiple workers.

### Alternatives Considered

- PostgreSQL
- MySQL
- MongoDB
- SQLite

### Reason for Selection

PostgreSQL provides:

- ACID transactions.
- Relational integrity.
- Foreign key constraints.
- JSONB support.
- Indexing capabilities.
- Row-level locking.
- `FOR UPDATE SKIP LOCKED` for concurrent job claiming.

These capabilities allow us to implement event persistence and queue processing using one database system.

### Trade-offs

**Advantages:**
- Strong transactional guarantees.
- Reliable relational data modeling.
- Suitable for concurrent queue operations.
- No separate message broker required initially.

**Disadvantages:**
- High-volume queue processing can compete with normal application queries.
- Queue cleanup and indexing require careful management.
- A relational database may become a bottleneck at sufficiently high processing volumes.

### Revisit When

Queue throughput, database contention, or operational requirements justify introducing a dedicated message broker.

---

## ADR-003: Implement a Custom PostgreSQL-Backed Job Queue

**Decision:** Implement the initial job queue using PostgreSQL instead of adopting an external queue framework.

### Problem

Webhook delivery must happen asynchronously and reliably.

Jobs must survive application restarts, support concurrent workers, and allow recovery after worker crashes.

### Alternatives Considered

- PostgreSQL-backed custom queue.
- Redis with Celery or RQ.
- RabbitMQ.
- Apache Kafka.

### Reason for Selection

PostgreSQL already provides durable storage and transaction management.

A custom queue also allows us to implement and understand:

- Job claiming.
- Row locking.
- Worker coordination.
- Lease expiration.
- Retry scheduling.
- Crash recovery.

This is a deliberate engineering and learning decision for the initial version.

### Trade-offs

**Advantages:**
- No additional infrastructure.
- Event persistence and job creation can share a transaction.
- Strong control over queue behavior.
- Easier local setup.

**Disadvantages:**
- Requires implementing queue-management logic.
- Database contention may increase as worker concurrency grows.
- Queue maintenance becomes our responsibility.
- Not necessarily as efficient as specialized brokers at large scale.

### Revisit When

Queue throughput, database load, or operational complexity makes a dedicated broker more appropriate.

---

## ADR-004: Use Asynchronous Event Processing

**Decision:** Separate event ingestion from webhook delivery using background workers.

### Problem

Direct synchronous webhook delivery makes the producer dependent on the availability and response time of external endpoints.

### Alternatives Considered

- Synchronous HTTP delivery.
- In-process background tasks.
- Independent background worker processes.

### Reason for Selection

Independent workers allow event ingestion and delivery to operate separately.

The API can acknowledge an event after successful persistence, while workers handle outbound HTTP requests independently.

### Trade-offs

**Advantages:**
- Reduced producer-side latency.
- Better isolation from external service failures.
- Independent processing capacity.
- Support for concurrent delivery.

**Disadvantages:**
- Introduces eventual consistency between event acceptance and delivery completion.
- Requires job-state management.
- Requires recovery and retry mechanisms.

### Revisit When

The processing architecture requires independently deployable services or more advanced broker-based event distribution.

---

## ADR-005: Adopt At-Least-Once Delivery Semantics

**Decision:** Implement at-least-once delivery rather than claiming exactly-once HTTP delivery.

### Problem

Network failures can make it impossible for the sender to determine whether a receiver processed a request.

For example:

1. RelayForge sends a webhook.
2. The receiving server processes the request.
3. The receiving server sends HTTP 200.
4. The network connection fails before RelayForge receives the response.
5. RelayForge cannot distinguish successful processing from an unsuccessful delivery.

Retrying may produce a duplicate request.

### Alternatives Considered

- At-most-once delivery.
- At-least-once delivery.
- Exactly-once delivery.

### Reason for Selection

At-least-once delivery provides a practical reliability model.

RelayForge will retry uncertain or failed deliveries according to its retry policy.

Each delivery will have a stable identifier that receiving applications can use for deduplication.

### Trade-offs

**Advantages:**
- Better protection against silently lost deliveries.
- Supports automatic retry.
- Allows recovery from worker crashes.

**Disadvantages:**
- Duplicate HTTP requests are possible.
- Receiving applications must implement idempotent processing.
- Exactly-once external side effects cannot be guaranteed by RelayForge alone.

### Revisit When

The delivery contract or downstream integration requirements change. The system must not claim stronger delivery guarantees without a mechanism that actually provides them.

---

## ADR-006: Use Idempotency Keys for Event Ingestion

**Decision:** Support organization-scoped idempotency keys.

### Problem

Clients may retry event submissions because of network failures or missing responses.

Without idempotency, repeated submissions can create duplicate events and delivery jobs.

### Alternatives Considered

- Accept every request independently.
- Deduplicate using payload hashes.
- Use explicit client-provided idempotency keys.

### Reason for Selection

Explicit idempotency keys provide a clear way for clients to identify repeated submissions.

A unique database constraint on organization ID and idempotency key prevents duplicate event creation.

The request content hash will help identify conflicting reuse of the same key.

### Trade-offs

**Advantages:**
- Prevents duplicate event creation from repeated client submissions.
- Uses database-enforced uniqueness.
- Works across multiple API instances.

**Disadvantages:**
- Requires an idempotency retention policy.
- Clients must generate and reuse keys correctly.
- Additional database storage and lookup operations are required.

### Revisit When

The system requires more advanced deduplication policies or event-retention management.

---

## ADR-007: Use Independent Worker Processes

**Decision:** Run background workers independently of the API process.

### Problem

The API should not be responsible for executing long-running webhook requests.

A worker failure should not directly interrupt event ingestion.

### Alternatives Considered

- FastAPI BackgroundTasks.
- In-process asynchronous tasks.
- Independent worker processes.

### Reason for Selection

Independent processes provide stronger isolation and allow worker concurrency to be controlled separately from API concurrency.

They also make it possible to simulate crashes and implement recovery mechanisms.

### Trade-offs

**Advantages:**
- Independent scaling.
- Better failure isolation.
- Separate worker configuration.
- More realistic distributed-systems behavior.

**Disadvantages:**
- Requires inter-process coordination.
- Introduces deployment and process-management complexity.
- Requires database-based job ownership.

### Revisit When

The platform needs distributed worker deployment or a dedicated job-processing infrastructure.

---

## ADR-008: Use Lease-Based Job Ownership

**Decision:** Implement leases for jobs claimed by workers.

### Problem

A worker may crash after claiming a job, leaving it permanently marked as PROCESSING.

### Alternatives Considered

- Permanent job ownership.
- Manual recovery.
- Time-limited worker leases.

### Reason for Selection

A lease assigns temporary ownership to a worker.

If the worker does not complete processing before the lease expires, the recovery manager can make the job eligible for processing again.

### Trade-offs

**Advantages:**
- Enables automatic recovery.
- Prevents jobs from remaining permanently stuck.
- Supports independent worker processes.

**Disadvantages:**
- Requires lease expiration management.
- Incorrect lease durations can cause unnecessary redelivery.
- A worker may still be executing an HTTP request when its lease expires.

### Revisit When

Worker execution becomes distributed across multiple machines or requires more advanced ownership and fencing mechanisms.

---

## ADR-009: Use Exponential Backoff for Retries

**Decision:** Implement configurable exponential backoff with jitter.

### Problem

Immediately retrying failed webhook requests can overwhelm unavailable destination services.

### Alternatives Considered

- Immediate retries.
- Fixed retry intervals.
- Exponential backoff.
- Exponential backoff with jitter.

### Reason for Selection

Exponential backoff progressively increases the time between retry attempts.

Jitter introduces randomness to reduce synchronized retries across multiple jobs.

### Trade-offs

**Advantages:**
- Reduces unnecessary repeated requests.
- Gives failing services time to recover.
- Helps prevent retry storms.

**Disadvantages:**
- Increases eventual delivery time.
- Requires retry scheduling and configuration.
- Requires careful failure classification.

### Revisit When

Different endpoint classes require specialized retry policies or more advanced scheduling strategies.

---

## ADR-010: Use SQLAlchemy and Alembic

**Decision:** Use SQLAlchemy for database interaction and Alembic for schema migrations.

### Problem

The application needs a maintainable database access layer and a controlled way to evolve its schema.

### Alternatives Considered

- Raw SQL only.
- SQLAlchemy.
- Other Python ORM solutions.

### Reason for Selection

SQLAlchemy provides structured database interaction, transaction management, and support for complex queries.

Alembic provides version-controlled database schema migrations.

Raw SQL will still be used where PostgreSQL-specific operations provide clearer or more efficient implementations, particularly for queue claiming.

### Trade-offs

**Advantages:**
- Structured database models.
- Reusable query logic.
- Migration history.
- Support for explicit transaction management.

**Disadvantages:**
- Additional abstraction.
- ORM behavior must be understood.
- Complex queue operations may require lower-level SQL.

### Revisit When

Performance measurements or specialized database requirements justify changing the persistence approach.

---

## 2. Summary of Initial Architectural Decisions

| Area | Decision |
|---|---|
| Backend framework | FastAPI |
| Language | Python |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Queue | Custom PostgreSQL-backed queue |
| Processing | Independent worker processes |
| Delivery semantics | At-least-once |
| Duplicate prevention | Idempotency keys |
| Worker coordination | Row locking and leases |
| Retry strategy | Exponential backoff with jitter |
| Testing | pytest |
| CI | GitHub Actions |
| Deployment | Local development environment |

---

## 3. Future Architectural Improvements

The following decisions are intentionally deferred:

1. Introduce Redis or RabbitMQ if database-backed queue throughput becomes insufficient.
2. Introduce distributed tracing if the system expands across multiple services.
3. Implement database partitioning if event and delivery history grows significantly.
4. Introduce horizontal API deployment when ingestion capacity requires it.
5. Consider multi-region deployment if availability requirements justify the added complexity.

These improvements shall be supported by actual measurements and requirements rather than introduced merely to increase technology complexity.

---

## 4. Decision Review Policy

Architectural decisions shall be revisited when:

- Performance benchmarks identify bottlenecks.
- Reliability testing exposes design limitations.
- New requirements cannot be supported efficiently.
- Operational complexity increases significantly.

Changes shall be documented with updated decision records and corresponding implementation changes.

---

**End of Document — RelayForge Architectural Decisions v0.1.0**
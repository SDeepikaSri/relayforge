# RelayForge — System Architecture

**Project:** RelayForge  
**Version:** 0.1.0  
**Status:** Initial Design  
**Architecture Style:** Modular Monolith + Asynchronous Worker Architecture

---

## 1. Architecture Overview

RelayForge follows a modular backend architecture with asynchronous event processing.

The platform consists of:

1. REST API layer.
2. Authentication and authorization layer.
3. Business service layer.
4. PostgreSQL persistence layer.
5. Persistent job queue.
6. Independent background workers.
7. Retry and recovery mechanisms.
8. Monitoring and analytics interfaces.

The API application and background workers operate as separate processes but share the same PostgreSQL database.

The initial implementation uses a modular monolith rather than microservices. This reduces operational complexity while maintaining clear component boundaries.

---

## 2. High-Level Architecture

```mermaid
flowchart TD
    A[External Applications] --> B[FastAPI REST API]

    B --> C[Authentication and Validation]
    C --> D[Event Service]

    D --> E[(PostgreSQL)]

    E --> F[Persistent Delivery Queue]

    F --> G[Worker Pool]

    G --> H[Delivery Manager]
    H --> I[External Webhook Endpoints]

    I --> H

    H --> J[Delivery History]
    J --> E

    G --> K[Retry Scheduler]
    K --> F

    L[Recovery Manager] --> F
    M[Monitoring API] --> E
    N[Dead Letter Queue] --> E
```

### Architectural principle

The event producer and event consumer are decoupled.

The producer is responsible for accepting and persisting events. Workers are responsible for delivering those events.

The API does not synchronously wait for external webhook endpoints.

---

## 3. Component Responsibilities

### 3.1 REST API Layer

**Technology:** FastAPI

Responsibilities:

- Expose HTTP endpoints.
- Validate request payloads.
- Authenticate incoming requests.
- Apply rate limits.
- Invoke appropriate business services.
- Return structured HTTP responses.

The API layer shall not directly contain queue-processing or webhook-delivery logic.

### 3.2 Authentication Layer

Responsibilities:

- Validate organization API keys.
- Resolve the organization associated with a key.
- Reject invalid or revoked credentials.
- Enforce organization-level resource isolation.

API keys will be generated using secure random values. Only their hashes will be persisted.

### 3.3 Event Service

Responsibilities:

- Accept validated event requests.
- Check idempotency keys.
- Identify eligible webhook endpoints.
- Persist the event.
- Create initial delivery jobs.
- Commit the event and delivery jobs atomically.

The service layer coordinates database operations through a single transaction.

### 3.4 Database Layer

**Technology:** PostgreSQL

PostgreSQL acts as:

- Primary application database.
- Event store.
- Persistent job queue.
- Delivery history store.

It stores organization records, API keys, endpoint configurations, events, delivery jobs and attempt history.

### 3.5 Persistent Queue

The queue is implemented using PostgreSQL tables rather than an external message broker.

Responsibilities:

- Store pending delivery jobs.
- Track job states.
- Manage scheduling timestamps.
- Track worker ownership.
- Coordinate concurrent job claiming.
- Support recovery of expired jobs.

Workers will use transactional row locking with `FOR UPDATE SKIP LOCKED` when claiming jobs.

This allows multiple workers to claim different available jobs without blocking each other on the same queue rows.

### 3.6 Worker Pool

Workers run independently of the API server.

Responsibilities:

1. Claim eligible jobs.
2. Load the event and endpoint details.
3. Construct outbound HTTP requests.
4. Sign requests using HMAC.
5. Send webhook requests.
6. Record delivery results.
7. Schedule retries when appropriate.
8. Update delivery status.

Multiple worker processes can run simultaneously.

### 3.7 Retry Scheduler

Responsibilities:

- Identify retryable failures.
- Calculate the next retry time.
- Apply exponential backoff.
- Enforce maximum retry attempts.
- Move exhausted deliveries to the DEAD state.

An illustrative retry schedule is:

```text
Attempt 1: Immediate
Attempt 2: After 2 seconds
Attempt 3: After 4 seconds
Attempt 4: After 8 seconds
Attempt 5: After 16 seconds
```

The actual delay will be configurable and will include jitter to reduce synchronized retry traffic.

### 3.8 Recovery Manager

Responsibilities:

- Identify jobs with expired processing leases.
- Determine whether a worker abandoned a job.
- Make eligible jobs available for processing again.
- Prevent permanently stuck PROCESSING jobs.

### 3.9 Dead Letter Queue

The Dead Letter Queue contains delivery jobs that have exhausted their configured retry attempts or encountered terminal failures.

Responsibilities:

- Preserve failed delivery records.
- Allow inspection of failure information.
- Support authorized replay operations.
- Retain historical delivery attempts.

### 3.10 Monitoring and Analytics

Responsibilities:

- Expose queue statistics.
- Track delivery success and failure counts.
- Calculate delivery latency.
- Expose retry statistics.
- Provide organization-specific delivery analytics.

---

## 4. Data Model

The initial database contains the following core entities.

### 4.1 Organizations

Stores organization information.

Key fields:

- id — Primary key.
- name — Organization name.
- is_active — Boolean.
- created_at — Registration timestamp.

### 4.2 API Keys

Stores organization authentication credentials.

Key fields:

- id — Primary key.
- organization_id — Foreign key.
- key_hash — Hashed API key.
- key_prefix — Public Identifier.
- created_at — Creation timestamp.
- revoked_at — Revocation timestamp.

### 4.3 Endpoints

Stores registered webhook destinations.

Key fields:

- id — Primary key.
- organization_id — Foreign key.
- url — Destination URL.
- description — URL description.
- signing_secret — Protected endpoint signing secret.
- is_active — Endpoint status.
- created_at — Registration timestamp.

### 4.4 Events

Stores original incoming events.

Key fields:

- id — Primary key.
- organization_id — Foreign key.
- event_type — Event classification.
- payload — JSONB event payload.
- idempotency_key — Client-provided request identifier.
- request_hash — Hash of normalized request content.
- created_at — Event creation timestamp.

A unique constraint shall be applied to the organization and idempotency key combination.

### 4.5 Deliveries

Represents an individual delivery job for an event and destination.

Key fields:

- id — Primary key.
- organization_id — Foreign key.
- event_id — Foreign key.
- endpoint_id — Foreign key.
- status — Current job state.
- attempts — Number of attempts made.
- next_attempt_at — Next eligible processing time.
- locked_by — Worker identifier.
- lease_expires_at — Job lease expiration.
- created_at — Job creation timestamp.
- updated_at — Last update timestamp.

### 4.6 Delivery Attempts

Stores individual delivery execution history.

Key fields:

- id — Primary key.
- delivery_id — Foreign key.
- attempt_number — Attempt sequence.
- started_at — Execution start time.
- completed_at — Execution completion time.
- response_status — HTTP response code, if received.
- response_body_excerpt — Bounded response information.
- error_message — Failure details where applicable.

Delivery records represent current job state, while delivery attempt records preserve execution history.

---

## 5. Event Ingestion Flow

When an application submits an event:

1. Receive the HTTP request.
2. Validate the API key.
3. Identify the organization.
4. Validate the event type and payload.
5. Check the idempotency key.
6. Retrieve active endpoints belonging to the organization.
7. Begin a database transaction.
8. Insert the event.
9. Insert a delivery job for each eligible endpoint.
10. Commit the transaction.
11. Return HTTP 202 Accepted.

If any required database operation fails, the transaction shall be rolled back.

This prevents partially created event workflows.

---

## 6. Worker Processing Flow

A worker follows this process:

1. Open a database transaction.
2. Select an eligible PENDING delivery.
3. Lock the selected row using `FOR UPDATE SKIP LOCKED`.
4. Change its status to PROCESSING.
5. Assign a worker identifier.
6. Set the lease expiration timestamp.
7. Commit the claim transaction.
8. Load the event and destination.
9. Send the HTTP request outside the database transaction.
10. Record the delivery result in a new transaction.
11. Update the job state.

The outbound HTTP request must not be executed while holding the queue-row database lock.

This reduces lock duration and allows other workers to process other jobs.

---

## 7. Delivery State Machine

```mermaid
stateDiagram-v2
    [*] --> PENDING

    PENDING --> PROCESSING: Worker claims job

    PROCESSING --> SUCCEEDED: Successful response
    PROCESSING --> PENDING: Retryable failure
    PROCESSING --> DEAD: Terminal or exhausted failure

    PROCESSING --> PENDING: Lease expires and recovery occurs

    SUCCEEDED --> [*]
    DEAD --> PENDING: Authorized replay
```

State transitions shall be validated to prevent invalid updates.

A replay shall be auditable and shall preserve previous attempt history.

---

## 8. Retry Strategy

The initial retry strategy uses exponential backoff.

Formula:

```text
delay = min(initial_delay * 2^(attempt_number - 1), max_delay)
```

Random jitter shall be added to avoid large groups of jobs retrying simultaneously.

Retry classification shall distinguish:

- Network connection errors.
- Request timeouts.
- HTTP 429 responses.
- HTTP 5xx responses.
- Permanent HTTP 4xx responses.

Retry behavior shall be configurable and tested.

---

## 9. Concurrency and Worker Coordination

Multiple worker processes will access the same PostgreSQL-backed queue.

To avoid multiple workers claiming the same job:

- Workers will claim rows inside short transactions.
- `FOR UPDATE SKIP LOCKED` will be used.
- Claimed jobs will transition to PROCESSING.
- Worker ownership will be recorded.
- Lease expiration will support recovery.

A lease prevents permanent ownership of jobs by failed workers.

However, lease expiration alone cannot guarantee that an old worker has stopped making an external HTTP request. Therefore, delivery remains at-least-once, and receiving applications must handle duplicate delivery identifiers.

---

## 10. Failure Handling

| Failure | Expected behavior |
|---|---|
| Invalid API key | Reject request |
| Invalid event payload | Return validation error |
| Duplicate idempotency key | Return original event result |
| Idempotency key reused with different content | Return conflict |
| Database failure during ingestion | Roll back transaction |
| Destination timeout | Record failure and retry |
| Destination HTTP 500 | Retry according to policy |
| Permanent HTTP 4xx | Mark terminal failure |
| Worker crash | Recover after lease expiry |
| Maximum retry attempts reached | Move to DEAD |
| Database failure during result update | Allow safe recovery and possible redelivery |

---

## 11. Initial Deployment Architecture

The initial version will run locally.

```text
Developer Machine
│
├── FastAPI Application
│
├── PostgreSQL Database
│
├── Worker Process 1
│
├── Worker Process 2
│
├── Retry / Recovery Process
│
└── Local Webhook Receiver
```

All components communicate through local network connections and PostgreSQL.

The application shall be configurable through environment variables.

---

## 12. Future Scalability Considerations

The initial architecture uses PostgreSQL as the persistent queue.

If processing volume increases significantly, potential improvements include:

- Introducing Redis or a dedicated message broker.
- Separating API and worker deployments.
- Adding database connection pooling.
- Partitioning large event and delivery tables.
- Introducing distributed metrics and tracing.
- Adding horizontal worker scaling.
- Separating high-volume organizations into dedicated processing partitions.

These are future architectural options, not requirements for the initial implementation.

---

**End of Document — RelayForge Architecture v0.1.0**
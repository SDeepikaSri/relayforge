
# RelayForge — Database Design

## 1. Overview

RelayForge uses PostgreSQL as its primary persistent data store.

The database is designed to support a multi-tenant webhook delivery platform where organizations can register webhook endpoints, submit events, and track asynchronous delivery attempts.

The schema focuses on:

- Multi-tenant data isolation
- Reliable event persistence
- Idempotent event ingestion
- Persistent delivery job management
- Delivery attempt history
- Concurrent worker execution
- Retry scheduling and crash recovery

### Technology

| Component | Technology |
|---|---|
| Database | PostgreSQL 18 |
| ORM | SQLAlchemy 2.0 |
| Database driver | Psycopg 3 |
| Migration tool | Alembic |
| Primary key | UUID |
| Timestamp type | TIMESTAMPTZ |
| Event payload | JSONB |

---

## 2. Database Architecture

The database contains six core tables:

1. `organizations`
2. `api_keys`
3. `endpoints`
4. `events`
5. `deliveries`
6. `delivery_attempts`

Each table has a specific responsibility.

| Table | Responsibility |
|---|---|
| organizations | Stores tenant information |
| api_keys | Stores hashed API credentials |
| endpoints | Stores registered webhook destinations |
| events | Stores incoming events and their payloads |
| deliveries | Stores delivery jobs and their current state |
| delivery_attempts | Stores the history of individual delivery executions |

The `alembic_version` table is maintained separately by Alembic to track database migration versions.

---

## 3. Entity Relationships

The primary relationships are:

- One organization can have multiple API keys.
- One organization can register multiple endpoints.
- One organization can create multiple events.
- One organization can have multiple deliveries.
- One event can generate multiple deliveries.
- One endpoint can receive multiple deliveries.
- One delivery can have multiple delivery attempts.

### Relationship diagram

```text
                    ORGANIZATIONS
                    /     |      \
                   /      |       \
                  /       |        \
             API_KEYS  ENDPOINTS   EVENTS
                          |          |
                          |          |
                          |          |
                          +----+-----+
                               |
                           DELIVERIES
                               |
                               |
                       DELIVERY_ATTEMPTS
```

A delivery represents the association between an event and a registered endpoint.

For example, if an organization submits one event and has three active endpoints, RelayForge can create three delivery records for that event.

Each delivery is tracked independently.

---

## 4. Table Design

### 4.1 organizations

Stores tenant accounts.

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| name | VARCHAR(150) | Organization name |
| is_active | BOOLEAN | Whether the organization is active |
| created_at | TIMESTAMPTZ | Account creation time |

**Purpose:**

Organizations provide the tenant boundary for RelayForge.

Every API key, endpoint, and event belongs to an organization.

The `is_active` field allows the platform to disable an organization without deleting its historical data.

### 4.2 api_keys

Stores API authentication credentials.

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| organization_id | UUID | References organizations |
| key_hash | VARCHAR(64) | Hash of the API key |
| key_prefix | VARCHAR(12) | Non-secret key identifier |
| created_at | TIMESTAMPTZ | Creation time |
| revoked_at | TIMESTAMPTZ | Revocation time |

**Purpose:**

API keys authenticate organizations when they submit events or access protected resources.

Security decisions:

- Raw API keys are never stored in the database.
- Only the key hash is persisted.
- The prefix helps identify a key without exposing its secret.
- A non-null `revoked_at` indicates that a key has been revoked.

The `organization_id` foreign key associates each API key with its owner.

### 4.3 endpoints

Stores registered webhook destinations.

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| organization_id | UUID | References organizations |
| url | TEXT | Destination webhook URL |
| description | VARCHAR(200) | Optional endpoint description |
| signing_secret | TEXT | Encrypted signing secret |
| is_active | BOOLEAN | Endpoint activation status |
| created_at | TIMESTAMPTZ | Registration time |

**Purpose:**

An endpoint represents an external HTTP destination to which RelayForge delivers events.

Important considerations:

- An endpoint belongs to exactly one organization.
- Inactive endpoints should not receive new deliveries.
- Signing secrets must be recoverable for HMAC request signing, so they must be encrypted rather than hashed.
- The database stores the encrypted secret, not the plaintext secret.

A composite unique constraint is defined on:

`(organization_id, id)`

This supports tenant-aware composite foreign keys from the deliveries table.

### 4.4 events

Stores incoming events submitted by organizations.

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| organization_id | UUID | References organizations |
| event_type | VARCHAR(150) | Event category |
| payload | JSONB | Event data |
| idempotency_key | VARCHAR(255) | Client-provided deduplication key |
| request_hash | VARCHAR(64) | Hash of the normalized request |
| created_at | TIMESTAMPTZ | Event creation time |

**Purpose:**

Events are the source records for webhook delivery.

The JSONB column allows flexible event payloads without requiring a separate database schema for every event type.

#### Idempotency

The database enforces:

`UNIQUE (organization_id, idempotency_key)`

This prevents the same organization from creating multiple events using the same idempotency key.

The `request_hash` helps distinguish between:

- A repeated request with the same key and same content.
- A repeated request with the same key but different content.

The application layer will use this information to determine whether to return the existing event or reject conflicting reuse of an idempotency key.

A second unique constraint exists on:

`UNIQUE (organization_id, id)`

This supports tenant-aware composite foreign keys.

### 4.5 deliveries

Stores persistent webhook delivery jobs.

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| organization_id | UUID | Owning organization |
| event_id | UUID | Associated event |
| endpoint_id | UUID | Destination endpoint |
| status | VARCHAR(20) | Current delivery state |
| attempts | INTEGER | Number of attempts |
| next_attempt_at | TIMESTAMPTZ | Earliest next execution time |
| locked_by | VARCHAR(100) | Worker currently holding the lease |
| lease_expires_at | TIMESTAMPTZ | Lease expiration time |
| created_at | TIMESTAMPTZ | Delivery creation time |
| updated_at | TIMESTAMPTZ | Last update time |

**Purpose:**

This is the central table for asynchronous delivery processing.

Unlike an in-memory queue, delivery jobs are persisted in PostgreSQL. They remain available across application restarts and worker failures.

#### Delivery statuses

| Status | Meaning |
|---|---|
| PENDING | Waiting for processing |
| PROCESSING | Currently claimed by a worker |
| SUCCEEDED | Successfully delivered |
| DEAD | Permanently failed or exhausted retries |

The database enforces a check constraint so that only these statuses can be stored.

The `attempts` field also has a check constraint requiring its value to be non-negative.

#### Worker lease fields

- `locked_by` identifies the worker that claimed the delivery.
- `lease_expires_at` indicates when that worker's lease expires.

These fields support recovery when a worker crashes or becomes unavailable.

The delivery record can be reclaimed after its lease expires, subject to the recovery logic implemented by the worker system.

#### Tenant consistency

The deliveries table uses composite foreign keys:

`(organization_id, event_id)` references `(organization_id, id)` in events.

`(organization_id, endpoint_id)` references `(organization_id, id)` in endpoints.

This prevents a delivery from associating an event from one organization with an endpoint belonging to another organization.

The referenced tables therefore require composite unique constraints on `(organization_id, id)`.

### 4.6 delivery_attempts

Stores the execution history of delivery jobs.

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| delivery_id | UUID | Associated delivery |
| attempt_number | INTEGER | Attempt sequence number |
| started_at | TIMESTAMPTZ | Execution start time |
| completed_at | TIMESTAMPTZ | Execution completion time |
| response_status | INTEGER | HTTP response status |
| response_body_excerpt | TEXT | Limited response body |
| error_message | TEXT | Failure information |

**Purpose:**

The deliveries table stores the current state of a job, while delivery_attempts stores its execution history.

For example, a delivery may have:

- Attempt 1: HTTP 500
- Attempt 2: Connection timeout
- Attempt 3: HTTP 200

Each execution is represented by a separate delivery_attempts record.

Constraints:

- `UNIQUE (delivery_id, attempt_number)`
- `CHECK (attempt_number > 0)`

This ensures that attempt numbers are positive and cannot repeat within the same delivery.

---

## 5. Referential Integrity and Constraints

RelayForge uses database constraints to protect data consistency.

### Primary keys

Every core table uses a UUID primary key.

UUIDs provide globally unique identifiers without requiring sequential ID allocation.

### Foreign keys

Foreign keys maintain relationships between records.

The schema uses `ON DELETE RESTRICT` to prevent deleting referenced records and accidentally losing delivery or event history.

### Composite foreign keys

Composite foreign keys enforce organization-level consistency.

A normal foreign key can verify that an endpoint exists.

A composite foreign key additionally verifies that the endpoint belongs to the same organization as the delivery.

This moves an important tenant-isolation guarantee into the database itself.

### Unique constraints

| Constraint | Purpose |
|---|---|
| API key hash | Prevents duplicate stored key hashes |
| Organization + idempotency key | Prevents duplicate event ingestion |
| Organization + event ID | Supports tenant-aware event references |
| Organization + endpoint ID | Supports tenant-aware endpoint references |
| Event + endpoint | Prevents duplicate delivery records for the same pair |
| Delivery + attempt number | Prevents duplicate attempt numbers |

### Check constraints

The database validates:

- Delivery attempts cannot be negative.
- Delivery status must be one of the allowed values.
- Delivery attempt numbers must be greater than zero.

These checks protect the database even if application-level validation is bypassed.

---

## 6. Indexing Strategy

Indexes are designed around expected query patterns rather than adding indexes indiscriminately.

| Index | Columns | Purpose |
|---|---|---|
| idx_events_org_created | organization_id, created_at | Retrieve an organization's events in chronological order |
| idx_deliveries_pending | next_attempt_at, created_at | Find pending jobs ready for processing |
| idx_deliveries_lease_expiry | lease_expires_at | Find expired worker leases |
| idx_attempts_delivery_started | delivery_id, started_at | Retrieve a delivery's attempt history |
| ix_api_keys_organization_id | organization_id | Find an organization's API keys |
| ix_endpoints_organization_id | organization_id | Find an organization's endpoints |

### Partial indexes

Two indexes are partial indexes.

**Pending delivery index:**

```sql
CREATE INDEX idx_deliveries_pending
ON deliveries (next_attempt_at, created_at)
WHERE status = 'PENDING';
```

Only pending deliveries are included.

This reduces the index size compared with indexing every delivery record.

**Lease expiry index:**

```sql
CREATE INDEX idx_deliveries_lease_expiry
ON deliveries (lease_expires_at)
WHERE status = 'PROCESSING';
```

Only currently processing deliveries are included.

This supports efficient identification of jobs whose worker leases may have expired.

---

## 7. Transaction Strategy

Database transactions are important for reliable event ingestion.

When an organization submits an event, the intended workflow is:

1. Validate the incoming request.
2. Authenticate the organization.
3. Check the idempotency key.
4. Insert the event.
5. Identify eligible endpoints.
6. Create corresponding delivery records.
7. Commit the transaction.

The event and its initial delivery records must be committed atomically.

If delivery creation fails, the event insertion should also roll back.

This prevents events from being persisted without their corresponding delivery jobs.

The API should return `202 Accepted` after the event and delivery records have been successfully persisted, rather than waiting for external webhook requests to complete.

---

## 8. Queue Processing Strategy

PostgreSQL acts as both the persistent data store and the job queue.

Workers will claim jobs using:

`SELECT ... FOR UPDATE SKIP LOCKED`

This allows multiple workers to process different delivery records concurrently without claiming the same available job.

The intended processing flow is:

1. Begin a short database transaction.
2. Select eligible pending deliveries.
3. Lock selected rows using `FOR UPDATE SKIP LOCKED`.
4. Mark the selected deliveries as PROCESSING.
5. Assign the worker identifier and lease expiration.
6. Commit the transaction.
7. Perform the HTTP request outside the database transaction.
8. Record the attempt result.
9. Update the delivery status and scheduling information.

The external HTTP request must not run while holding the database row lock.

This prevents slow or unresponsive webhook destinations from keeping database transactions open unnecessarily.

---

## 9. Delivery Reliability

RelayForge is designed around **at-least-once delivery**.

A delivery can be attempted more than once.

For example:

1. A worker sends an HTTP request.
2. The receiver processes it successfully.
3. The connection fails before the sender receives the response.
4. RelayForge cannot determine whether the receiver processed the event.
5. The delivery may be retried.

This means duplicate delivery is possible.

Exactly-once delivery cannot be guaranteed merely through the sender's database transaction.

Receivers should use delivery identifiers or idempotency mechanisms to detect duplicate requests.

The delivery_attempts table provides the execution history required to investigate failures and retries.

---

## 10. Database Migrations

Alembic manages schema changes.

The initial migration creates the six core tables, their constraints, foreign keys, and indexes.

Migration commands:

```bash
# Generate a migration from model changes
alembic revision --autogenerate -m "description"

# Apply pending migrations
alembic upgrade head

# View current migration
alembic current

# View migration history
alembic history
```

Autogenerated migrations must always be reviewed before application.

Alembic tracks the applied migration revision in the `alembic_version` table.

---

## 11. Design Trade-offs

### PostgreSQL-backed queue instead of Redis

**Decision:** Use PostgreSQL as the persistent queue.

Advantages:
- No additional infrastructure.
- Delivery records and queue state share the same database.
- Event insertion and delivery creation can happen in one transaction.
- Row locking supports concurrent workers.
- Jobs survive application restarts.

Trade-off:

A dedicated message broker may provide greater throughput at larger scales. PostgreSQL queue contention and database load must be monitored as the system grows.

### UUID instead of auto-incrementing IDs

**Decision:** Use UUID primary keys.

Advantages:
- Globally unique identifiers.
- IDs can be generated independently by application instances.
- Easier distributed-system compatibility.

Trade-off:

UUID indexes can be larger and less sequential than integer-based indexes.

### Separate delivery and delivery_attempts tables

**Decision:** Store current delivery state separately from execution history.

Advantages:
- Current job state remains easy to query.
- Multiple attempts can be retained.
- Failures can be investigated independently.
- Retry history is not overwritten.

Trade-off:

Retrieving complete delivery history requires joining two tables.

### Composite foreign keys for tenant isolation

**Decision:** Enforce organization consistency through composite foreign keys.

Advantages:
- Prevents cross-tenant event and endpoint associations.
- Adds database-level protection.
- Reduces dependence on application-only validation.

Trade-off:

The referenced tables need additional composite unique constraints, and relationship definitions become more complex.

---

## 12. Current Implementation Status

The initial database layer includes:

- [x] PostgreSQL connection configuration
- [x] SQLAlchemy declarative base and session factory
- [x] Organization model
- [x] API key model
- [x] Endpoint model
- [x] Event model
- [x] Delivery model
- [x] Delivery attempt model
- [x] Tenant-aware composite foreign keys
- [x] Idempotency constraints
- [x] Delivery status and attempt check constraints
- [x] Queue and lease partial indexes
- [x] Initial Alembic migration
- [x] Model registration verification
- [x] Schema metadata inspection

### Next implementation phase

The next phase focuses on organization registration and API key authentication.

This will introduce the first application-level operations that interact with the database models.

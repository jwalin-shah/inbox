# Inbox Invariants

Tensor equations mapped to orbit oracles at `~/projects/orbit/docs/research/`.

---

## 1. Server/API Layer

Maps to: `web-platform-oracle.md`, `api-design-oracle.md` (see `docs/oracle-map.md` for mapping rationale).

### 1.1 Request ID Traceability

```
∀request: response.headers["X-Request-ID"] ≠ ""
```

**Rationale:** Every request-response pair must be traceable. Without a request ID, errors cannot be correlated to the request that caused them. The server currently has no middleware that injects `X-Request-ID` — this is a gap.

**Enforcement:** FastAPI middleware on `@app.middleware("http")` that generates a UUID and injects it into both the request state and the response headers.

**Oracle reference:** `api-design-oracle.md` — Request ID Correlation (every request gets a unique traceable ID).

### 1.2 Structured Error Responses

```
∀endpoint: (response.status_code ≥ 400) → response.body has "detail" key
```

**Rationale:** Every error response must be structured JSON with a `detail` field. Bare `500 Internal Server Error` HTML responses or unhandled exceptions that crash the connection are violations. The server uses `HTTPException` with structured JSON for most endpoints, but unhandled exceptions in route handlers can still produce bare 500s.

**Enforcement:** Global exception handler that catches unhandled `Exception` and `BaseException` and returns `JSONResponse({"detail": "Internal server error"})`.

**Oracle reference:** `api-design-oracle.md` — Structured Error Responses (all errors are JSON with a `detail` field).

### 1.3 Timeout on Long-Running Operations

```
∀long_running_op: has asyncio.wait_for(fn, timeout=deadline)
```

**Rationale:** Any operation that could block the event loop for more than a few seconds (external API calls, SQLite queries, subprocess execution) must have an explicit timeout. The server currently uses `asyncio.to_thread()` for blocking calls but does not uniformly wrap them in `asyncio.wait_for()`.

**Enforcement:** All `asyncio.to_thread()` calls that hit external services must be wrapped in `asyncio.wait_for()` with a per-operation deadline.

**Oracle reference:** `web-platform-oracle.md` — Request Timeout (every request to an external service has a timeout).

### 1.4 Connection Pool Hygiene

```
∀connection: used → (closed ∨ returned to pool)
```

**Rationale:** Every HTTP client connection, database connection, or network socket must be returned to its pool or closed after use. Leaked connections cause resource exhaustion. The server uses `httpx.Client()` and `httpx.AsyncClient()`, plus SQLite connections via `sqlite3.connect()`.

**Enforcement:** Use `contextlib.contextmanager` or `async with` for all connection-pool objects. SQLite connections in `services.py` use `with sqlite3.connect(...)` which auto-commits/closes on exit.

**Oracle reference:** `web-platform-oracle.md` — Connection Pool Hygiene (connections are returned to pool or closed).

---

## 2. Connector Layer

Maps to: `saltzer-schroeder-oracle.md`.

### 2.1 Auth Credential Check Before Use

```
∀connector: before data_access → explicit_auth_check(connector) = true
```

**Rationale:** Every connector must verify its credentials are valid before attempting data access. A connector that silently uses expired credentials should fail fast with a clear error, not hang or return empty results. The `connectors/base.py` has `AuthStatus` enum (`NEEDS_LOGIN`, `READY`, `EXPIRED`, `NEEDS_HUMAN`).

**Enforcement:** Every connector's `sync()` and `search()` methods check `AuthStatus` and raise `AuthError` if not `READY` before any data access.

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 2 (Fail-Safe Defaults): default decision is denial; failed auth check = denied access.

### 2.2 Rate Limiting (429 Backoff)

```
∀connector: (status_code == 429) → backoff(min(backoff * 2, max_backoff)) ∧ retry ≤ max_retries
```

**Rationale:** Every connector that talks to an external API must handle 429 responses with exponential backoff. The `connector_registry.py` has `DEFAULT_TIMEOUT_SECONDS = 12` but no backoff logic.

**Enforcement:** Each connector's API call wrapper implements exponential backoff with jitter on 429 responses. Maximum retries = 3, initial backoff = 1s, max backoff = 30s.

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 7 (Least Privilege) applied to resource consumption: no connector consumes more than its fair share of rate limit.

### 2.3 Non-Blocking Sync Operations

```
∀connector: sync_operation → asyncio.to_thread(sync_operation)
```

**Rationale:** Every connector sync operation must be wrapped in `asyncio.to_thread()` to avoid blocking the event loop. The FastAPI server runs on asyncio; blocking the event loop stalls all other requests.

**Enforcement:** All sync operations registered via `connector_registry.py` are called through `asyncio.to_thread()` in the server route handlers.

**Oracle reference:** `web-platform-oracle.md` — Non-Blocking I/O (all blocking operations are offloaded to thread pool).

### 2.4 External API Call Safety

```
∀external_api_call: has(timeout + retry + circuit_breaker)
```

**Rationale:** Every call to an external API (Google, GitHub, Apple, etc.) must have three safety layers: a timeout, a retry strategy, and a circuit breaker. The `egress_audit.py` module provides host allowlisting but no circuit breaker.

**Enforcement:** Each external API call wrapper implements:
- Timeout: `asyncio.wait_for(fn, timeout=N)` where N is per-API
- Retry: exponential backoff for transient failures (429, 5xx)
- Circuit breaker: fail fast when the API is down (3 consecutive failures → open circuit for 30s)

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 2 (Fail-Safe Defaults): when the circuit is open, default is to fail fast, not hang.

### 2.5 WhatsApp source coverage

```
∀coverage_record(source = whatsapp):
  available ⇔ readable(OpenHuman_WhatsApp_backing_store)
  ∧ accessibility_session ↛ historical_source_coverage
```

**Rationale:** An app-navigation or Accessibility session does not prove that historical WhatsApp messages are present in the local source index.

**Enforcement:** `_whatsapp_capture_config` and the connector coverage probe require the readable OpenHuman backing store; capture health must not fall back to Accessibility-only contacts.

**Oracle reference:** `data-quality-oracle.md` — source provenance and data-quality boundaries; `saltzer-schroeder-oracle.md` Principle 2 (Fail-Safe Defaults).

---

## 3. MCP Gateway

Maps to: `api-design-oracle.md`.

### 3.1 JSON-RPC 2.0 Structure

```
∀mcp_message: has(jsonrpc == "2.0") ∧ (has("method") ⊕ has("result") ⊕ has("error"))
```

**Rationale:** Every MCP message must conform to JSON-RPC 2.0 specification. The `mcp_gateway.py` uses Starlette routes with `Mount("/mcp", app=mcp.streamable_http_app())`.

**Enforcement:** MCP message parser validates `jsonrpc` field, verifies method/result/error mutual exclusion, and rejects malformed messages with a JSON-RPC error response.

**Oracle reference:** `api-design-oracle.md` — Protocol Conformance (all messages conform to the declared protocol specification).

### 3.2 Tool Call Validation

```
∀mcp_tool_call: validated(parameters) → can_execute(parameters)
```

**Rationale:** Every MCP tool call must have its parameters validated against the tool's schema before execution. Invalid parameters should be rejected with a clear error message, not silently ignored.

**Enforcement:** MCP server validates tool call parameters against the registered tool schema (parameters JSON Schema) before dispatching to the handler.

**Oracle reference:** `api-design-oracle.md` — Input Validation (all inputs validated against schema before processing).

### 3.3 Session Lifecycle

```
∀mcp_session: has(init → use → cleanup) lifecycle
```

**Rationale:** Every MCP session must have a well-defined lifecycle. Sessions must be initialized before use and cleaned up when done. The `mcp_gateway.py` integrates with `mcp_backend.py` and `memory_store.py`.

**Enforcement:** Session lifecycle is tracked in state. Uninitialized sessions reject all calls. Sessions are cleaned up on disconnect or timeout.

**Oracle reference:** `api-design-oracle.md` — Session Lifecycle (init → use → cleanup is explicit).

### 3.4 Control-plane authority boundary (P0)

```
∀call ∈ {submit_work, cancel_work, run_shortcut, verify_work, execution_submit}:
  executed(call) = 0
  ∧ spawn_default = 0
  ∧ ¬∃credential ∈ call.args: model_supplied_authority(credential)
  ∧ result(call) ∈ {accepted_for_intake, created, already_exists, DENIED}
  ∧ authority(call) = lookup(ApprovalStore)  // server-side only
```

`confirm = true` is intent, not a lease, capability, or approval.

```
∀call: confirm(call) = true ↛ authority(call)
```

Capture reuses EventStore identity; it is not a grant.

```
capture_mcp(obs) = EventStore.append(obs)
∧ capture_mcp(obs) ↛ approval_lease
```

Auth fails closed:

```
INBOX_CONTROL_PLANE_TOKEN = "" → ¬authorized(/mcp)
```

**Enforcement:** `mcp_control_plane.py` on `127.0.0.1:8002`. Fifteen tools
(the original ten, plus five execution-adapter tools registered in the same
`build_control_plane_mcp` -- see 3.7). `submit_work` may call Bridge `ingest`
via allowlisted `bridge_work_client.py` (`shell=False`, verb=`ingest` only)
and stores intake path/ids. No Bridge spawn, no model-supplied tokens, no
epistemic MCP tool. Bridge reject → DENIED ∧ ¬executor.
`execution_submit` never calls Bridge or any backend — it only appends a
typed ExecutionIntent to the same EventStore `capture` writes to (see 3.6).

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 2 (Fail-Safe Defaults) and Principle 3 (Complete Mediation).

### 3.5 Control-plane Streamable HTTP session lifecycle (P0)

```
make_control_plane_app = FastMCP.streamable_http_app
∧ lifespan(app) = session_manager.run()
∧ ¬Mount("/mcp", streamable_http_app())
∧ POST /mcp ↛ 307
∧ initialize(streamable_http_client, /mcp) → session
```

Transport repair must not change authority semantics:

```
transport_fix ↛ executed
∧ spawn_default = 0
∧ tools = {resolve, capture, submit_work, get_work, cancel_work, verify_work,
           run_shortcut, execution_submit, execution_status, execution_events,
           execution_inspect, execution_start, execution_run_status,
           execution_cancel, execution_verify_close}
```

**Rationale:** Nested `Mount("/mcp", mcp.streamable_http_app())` placed the handler at `/mcp/mcp` and never started `StreamableHTTPSessionManager.run()`, so a standards-compliant client could not `initialize`. FastMCP's own Streamable HTTP app is the native lifespan owner.

**Enforcement:** Integration test uses the official MCP Python client against uvicorn serving `make_control_plane_app()`.

**Oracle reference:** `api-design-oracle.md` — Session Lifecycle (init → use → cleanup is explicit).

---

### 3.6 ExecutionIntent declaration boundary (P0)

Prep for a future Mac-controller consumer (prop-448205ebb3b8). `execution_submit`
declares intent only; it is not the controller and never becomes one by itself.

```
execution_submit(work_ref, execution_mode, requested_backend, note) =
  EventStore.append(CaptureEvent{
    event_type: "execution.intent.v1",
    source_object_id: work_ref,
    payload: {work_ref, execution_mode, requested_backend, note, execution_claimed: false}
  })
∧ execution_submit(...) ↛ execution_log ≠ []
∧ execution_submit(...) ↛ lease_minted
∧ execution_submit(...) ↛ provider_selected
```

Both the reference shape and the classification fields are closed sets;
anything outside them, or any field the tool does not declare, fails closed:

```
work_ref ∈ {wrk_*, apr_*, sched_prop_*, evt_*}  // an id an existing durable surface already minted
∧ requested_backend ∈ {unspecified, mac_controller}
∧ execution_mode ∈ {dry_run, supervised}         // no "autonomous"/"live" mode exists yet
∧ ∀field ∉ {work_ref, execution_mode, requested_backend, note}: execution_submit(..., field=x) = DENIED
```

`execution_status` and `execution_events` are read-only projections of the
same EventStore `execution_submit` writes to — not a separate, weaker-audited
store, and not an in-memory cache that a restart would silently empty:

```
execution_status(work_ref) = {
  status: intents_recorded(work_ref) > 0 ? "intent_recorded" : "no_intent_recorded",
  latest_intent: EventStore.list_by_event_type("execution.intent.v1", work_ref)[0]
}
∧ execution_status(work_ref) ↛ claims a live run state  // "recorded", never "running"/"completed"
```

**Known limitation (documented per task instruction, not a blocking gap):**
`work_ref` format is validated against the four known id-prefixes; this slice
does not cross-check that the referenced id actually exists in its owning
store (`ControlPlane.work` is in-memory/non-durable, so tying a durable
intent's validity to it would be inconsistent across restarts). A future
slice can add existence-checking once there is a single durable index to
check against.

**Enforcement:** `mcp_control_plane.py` (`ControlPlane.execution_submit/status/events`),
`execution_intent.py` (bounded-field validation), `event_store.py`
(`EventStore.list_by_event_type`, read-only, adds no write surface).

**Runtime status (as of 2026-09-09):** this is a code-level invariant, not a
deployment claim. The canonical `com.inbox.mcp-control-plane` launchd process
(bind `127.0.0.1:8002`) runs from a separate checkout,
`~/.worktrees/inbox-runtime/main-478c785` — its own git checkout with an
independent `.git-common-dir`, unrelated to this worktree's object store.
Its live `/health` still reports the original seven tools; `execution_submit`,
`execution_status`, and `execution_events` exist only in this uncommitted
worktree until that separate checkout is updated and its process restarted
by whoever owns that canonical service. See
`work/overnight/execution-intent-authority-packet.md` for exact evidence and
the handoff runbook.

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 2 (Fail-Safe Defaults), Principle 3 (Complete Mediation), and Principle 6 (Least Privilege).

---

### 3.7 Governed execution-adapter boundary (P0)

`execution_adapter.py` is the narrow LifeOps-to-Orca adapter for actually
starting, inspecting, and closing out a run. As of PR-4, `ControlPlane`
constructs one `ExecutionAdapter` -- sharing `ControlPlane`'s own
`event_store`/`approval_store`, never a second store -- and
`build_control_plane_mcp` registers its five tools directly on the same
canonical MCP surface as the original ten. `CONTROL_PLANE_TOOL_NAMES` is now
fifteen entries; there is no second MCP server or app.

```
∀call ∈ {execution_inspect, execution_start, execution_run_status,
         execution_cancel, execution_verify_close}:
  spawn_default = 0
  ∧ result(call) ∈ {ok, created, DENIED}
  ∧ authority(execution_start) = AdmissionAuthority.check(admission_ref, work_id)
```

`execution_start` never reaches `subprocess.run()` unless authority grants:

```
execution_start(work_id, admission_ref, idempotency_key) =
  ¬granted(authority.check(admission_ref, work_id)) → DENIED ∧ ¬spawn
∧ granted(...) → validate_exact_worktree(decision.worktree_path)
                  ∧ provider ∈ EXECUTION_PROVIDER_COMMANDS
                  ∧ argv = build_orca_terminal_create_argv(...)  // fixed argv, shell=False
```

No HomeBase admission client and no Portfolio lease client exist anywhere in
this repository (verified by search; see
`work/overnight/execution-intent-authority-packet.md`). The only
`AdmissionAuthority` implementation shipped is `MissingAuthorityInterface`,
which always returns `granted=False, reason=authority_interface_missing`.
There is therefore no code path in this repo today that reaches
`subprocess.run()` from `execution_start` — the grant branch, the worktree
check, the provider-allowlist lookup, and the real `OrcaTerminalClient` are
implemented and unit-tested in isolation, but dead code from
`execution_start`'s own perspective.

Idempotency is scoped to `(work_id, idempotency_key)`, durable via the same
EventStore:

```
execution_start(w, a, k) twice with identical (w, a, k) → same result,
  idempotent_replay = true, exactly one execution.start_attempt.v1 event
∧ execution_start(w, a1, k) then execution_start(w, a2≠a1, k) → DENIED
  idempotency_key_conflict
```

Run status is a durable append-only projection, never a fabricated live
state:

```
execution_run_status(run_id) = {
  status: "not_found" if no execution.run.v1 event exists for run_id
          else latest(execution.run.v1, run_id).status
}
∧ execution_cancel/execution_verify_close on an unknown run_id → DENIED unknown_run
```

**Enforcement:** `execution_adapter.py` (`ExecutionAdapter`,
`MissingAuthorityInterface`, `validate_exact_worktree`,
`build_orca_terminal_*_argv`, `OrcaTerminalClient`), `event_store.py`
(`EventStore.list_by_event_type`, reused unmodified from 3.6),
`mcp_control_plane.py` (`ControlPlane.__init__` constructs the shared
`ExecutionAdapter`; `ControlPlane.execution_inspect/start/run_status/
cancel/verify_close` are thin delegating methods with no re-validation --
field/unknown-kwarg checks live once, in `ExecutionAdapter`; `build_control_plane_mcp`
registers the five `@mcp.tool()` wrappers alongside the original ten).

**Known limitation (documented, not a blocking gap):** `EXECUTION_PROVIDER_COMMANDS`
is empty until Portfolio authority publishes an approved provider→launcher-command
map. Until then, even a hypothetical future `AdmissionAuthority` that granted
would still deny at the provider-allowlist check.

**Runtime status (as of 2026-09-09):** the five execution-adapter tools are
now registered on the canonical `ControlPlane` MCP surface and appear in
`/health`'s `tools` list, with `execution_tools_exposed: true` and
`execution_authority_gated: true` -- but this is still code-level and
in-process only, in this uncommitted worktree. `execution_enabled` stays
`false`: `MissingAuthorityInterface` is still the only shipped
`AdmissionAuthority`, so `execution_start` denies before any subprocess
runs, and no code here claims a live canary. The live
`com.inbox.mcp-control-plane` launchd process still runs a separate
checkout, `~/.worktrees/inbox-runtime/main-478c785`, with its own
`.git-common-dir` -- none of this exists on that process until this branch
is merged there and it is restarted by whoever owns that canonical service.
See `work/overnight/execution-intent-authority-packet.md` for the deployment
handoff and the unchanged `REQUIRED_FROM_AUTHORITY` fields this slice still
depends on.

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 2 (Fail-Safe Defaults), Principle 3 (Complete Mediation), and Principle 6 (Least Privilege).

---

## 4. Data Integrity

Maps to: `data-quality-oracle.md` (see `docs/oracle-map.md` for mapping rationale).

### 4.1 Unique Message ID

```
∀message: has(unique_id) ∧ ¬∃message2: (message2.unique_id == message.unique_id) ∧ (message2 ≠ message)
```

**Rationale:** Every message across all sources must have a unique ID. The `service_models.py` `Msg` has `message_id` for Gmail (empty for iMessage). The `message_sync.py` uses `message_id` for Gmail dedup and `rowid` for iMessage.

**Enforcement:** Message index store enforces uniqueness constraint on message IDs. Duplicate IDs are rejected or merged.

**Oracle reference:** `data-quality-oracle.md` — Record Identity (every record must have a unique, stable identifier).

### 4.2 No Sync Duplicates

```
∀sync_operation: count(messages after sync) - count(messages before sync) = count(new messages)
```

**Rationale:** After any sync operation, no duplicate messages should exist. The `message_sync.py` uses `GMAIL_HISTORY_CURSOR` and `GMAIL_TIMESTAMP_CURSOR` for incremental sync and deduplicates via `seen` sets.

**Enforcement:** Sync operations verify that the resulting message count delta equals the number of new messages fetched. Any discrepancy is logged as a data integrity violation.

**Oracle reference:** `data-quality-oracle.md` — Idempotent Sync (re-running sync produces the same result as running it once).

### 4.3 Approval Store Consistency

```
∀approval_store_operation: (state before → operation → state after) is consistent
- state.approved → lease exists
- state.denied → no lease exists
- state.pending → no lease exists
```

**Rationale:** The `approval_store.py` manages approval requests through a lifecycle: `pending` → `approved` (with lease) or `denied`. Every transition must be recorded and consistent. The store also logs every event to `audit_log`.

**Enforcement:** Approval store enforces state machine transitions. Approving a request that is already decided raises `HTTPException(409)`. Every state change is logged to the audit log.

**Oracle reference:** `data-quality-oracle.md` — State Machine Consistency (every state transition produces a valid and consistent next state).

---

## 5. TUI Layer

Maps to: `apple-platform-oracle.md` patterns, `web-platform-oracle.md`.

### 5.1 Non-Blocking TUI Updates

```
∀tui_update: (I/O in render) → @work(thread=True, exit_on_error=False)
```

**Rationale:** Every TUI update that involves I/O (network requests, file reads, database queries) must be non-blocking. The `inbox.py` TUI uses Textual's `@work(thread=True, exit_on_error=False)` decorator for all network calls (confirmed: 20+ occurrences of this pattern).

**Enforcement:** All network calls in the TUI are wrapped in `@work(thread=True)` methods. Direct synchronous I/O in the render path is a violation.

**Oracle reference:** `apple-platform-oracle.md` — Responsive UI (the main thread never blocks on I/O).

### 5.2 Undo Capability

```
∀user_action: is_destructive → has(undo) ∨ has(confirmation)
```

**Rationale:** Every destructive user action (delete, archive, send) must have either an undo capability or a confirmation dialog. The TUI currently has no explicit undo mechanism for most operations.

**Enforcement:** Destructive operations (delete, archive, unsubcribe) require user confirmation before execution. Future: implement undo stack for reversible operations.

**Oracle reference:** `apple-platform-oracle.md` — Undo Support (destructive operations are reversible or confirmed).

---

## 6. Scheduler Layer

Maps to: `lamport-tla-oracle.md`, `ostep-oracle.md`.

### 6.1 Task State Machine

```
∀scheduled_message: status ∈ {"pending", "sent", "cancelled", "failed"}
∀followup_reminder: status ∈ {"active", "fired", "cancelled", "replied"}
```

**Rationale:** The `scheduler.py` defines `ScheduledMessage` and `FollowupReminder` with explicit state machines. Each state transition must be valid and recorded.

**Enforcement:** State transitions are validated. Transitions to invalid states (e.g., `pending` → `fired`) are rejected.

**Oracle reference:** `lamport-tla-oracle.md` — State Machine (every state transition is explicitly defined and validated).

### 6.2 Task Persistence

```
∀scheduled_task: created → survives(server_restart)
```

**Rationale:** All scheduled tasks must survive server restarts. The scheduler uses SQLite storage (`.inbox_scheduler.sqlite3`) for persistence.

**Enforcement:** Scheduler re-reads pending tasks from SQLite on startup. No in-memory-only scheduling.

**Oracle reference:** `ostep-oracle.md` — Persistence (data survives process restart).

---

## 7. Egress Audit Layer

Maps to: `saltzer-schroeder-oracle.md`.

### 7.1 All Outbound Traffic Audited

```
∀outbound_request: logged_to(egress_audit_db)
```

**Rationale:** Every outbound HTTP request to external hosts must be logged to the egress audit database. The `egress_audit.py` module provides an allowlist (`INBOX_EGRESS_ALLOWLIST`) and auto-logs outbound traffic.

**Enforcement:** The egress_audit middleware intercepts all outbound HTTP requests via `httpx.AsyncClient` event hooks and logs them to `.inbox_egress_audit.sqlite3`.

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 6 (Complete Mediation): every access to every external resource must be checked for authority and logged.

### 7.2 Host Allowlist Enforcement

```
∀outbound_request: host ∈ allowlist ∨ host ∈ loopback
```

**Rationale:** Outbound traffic is restricted to explicitly allowed hosts (default: `api.github.com`, `maps.googleapis.com`) and loopback addresses. The `egress_audit.py` enforces this via `_is_local_host()` and `_ALLOWED_HOSTS`.

**Enforcement:** `EgressAuditMiddleware` blocks requests to hosts not in the allowlist with a 403 response. The allowlist is configurable via `INBOX_EGRESS_ALLOWLIST`.

**Oracle reference:** `saltzer-schroeder-oracle.md` Principle 1 (Economy of Mechanism): the allowlist is a small, explicit set of permitted hosts; everything else is denied by default.

---

## Invariant Classification

| Section | Invariant | P0/P1/P2 | Has Test? | Priority |
|---------|-----------|----------|-----------|----------|
| 1.1     | X-Request-ID | P1 | No | Medium |
| 1.2     | Structured errors | P1 | No | High |
| 1.3     | Timeout on long ops | P1 | No | High |
| 1.4     | Connection pool hygiene | P1 | No | Medium |
| 2.1     | Auth check before use | P0 | No | High |
| 2.2     | 429 backoff | P1 | No | Medium |
| 2.3     | Non-blocking sync | P1 | No | High |
| 2.4     | External API safety | P1 | No | High |
| 2.5     | WhatsApp source coverage | P1 | Yes | High |
| 3.1     | JSON-RPC structure | P1 | No | Medium |
| 3.2     | Tool call validation | P1 | No | High |
| 3.4     | Control-plane authority | P0 | Yes | High |
| 3.5     | Control-plane Streamable HTTP lifecycle | P0 | Yes | High |
| 4.1     | Unique message ID | P0 | No | High |
| 4.2     | No sync duplicates | P1 | No | High |
| 4.3     | Approval store consistency | P0 | No | High |
| 5.1     | Non-blocking TUI | P1 | No | Medium |
| 5.2     | Undo capability | P2 | No | Low |
| 6.1     | Task state machine | P1 | No | Low |
| 6.2     | Task persistence | P1 | No | Medium |
| 7.1     | Outbound audited | P1 | No | High |
| 7.2     | Host allowlist | P0 | No | High |

**Key:** P0 = safety/security/data-loss invariant (hard block). P1 = provable correctness invariant. P2 = style/design preference.

---
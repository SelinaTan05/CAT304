# ClassGuard · evidence for chapters 3–6

The diagrams describe the Phase 3 split prototype (balanced acoustic screening; optional local semantic gate). The proposed Pi is represented by a second local process. The single-process laptop fallback remains outside this design. Figure sources below are editable Mermaid. The figures folder contains rendered copies.

## Chapter 3 · Requirements and analysis

[Traceability](../ARCHITECTURE.md) maps each requirement to its implementation and test. The evidence comes from the original proposal, the team's handoff, source inspection and controlled runs. No field interviews or classroom study were conducted as part of this work.

### 3.1 · Use cases

```mermaid
flowchart LR
  T[Teacher] --- S([Sign in and out])
  A[Administrator] --- S
  T --- V([View alerts and details])
  A --- V
  T --- R([Play and review evidence])
  A --- R
  A --- D([Delete evidence])
  A --- G([Inspect audit history])
  A --- P([Set priority and retention])
  E[Edge device] --- C([Submit candidate])
  L[Expiry service] --- X([Purge expired records])
```

| Use case | Precondition and action | Result or exception |
|---|---|---|
| Review | A signed-in staff member selects a live incident and requests playback. | The server logs release and records the selected outcome. Expired records return 404. |
| Delete | An administrator confirms deletion. | The transaction removes details and audio, logs the actor and refreshes the feed. Teacher requests return 403. |
| Change policy | An administrator selects minimum severity and 1–365 days. | Older limits can shorten immediately. A longer setting applies only to new records. |
| Submit | A provisioned edge crosses the acoustic gate or explicitly enabled local speech rule. | The server requests matching context only after acceptance. A timeout can lose the event. |

### 3.2 · Activity diagram

```mermaid
flowchart TD
  A([Start capture]) --> B[Hold samples in RAM]
  B --> C{Acoustic or opt-in local speech trigger?}
  C -->|No| B
  C -->|Yes| D[Send up to 10 seconds]
  D --> E{Verifier and policy accept?}
  E -->|No| F[Release pending audio]
  E -->|Yes| G[Request original context]
  G --> H{Exact candidate slice and fresh?}
  H -->|No or timeout| F
  H -->|Yes| U{Cross-path duplicate?}
  U -->|Yes| F
  U -->|No| I[Encrypt and commit]
  I --> J[Notify signed-in staff]
  J --> K([Staff review])
  F --> B
```

### 3.3 · Sequence diagram

```mermaid
sequenceDiagram
  participant E as Edge
  participant M as MQTT
  participant V as Server
  participant P as PostgreSQL
  participant D as Dashboard
  Note over E: Optional bounded local ASR, discard ordinary text
  E->>M: Candidate audio, slice and event ID
  M->>V: Short PCM and scores
  V->>V: Verify and apply priority
  alt Accepted and not duplicate
    V->>M: Request event context
    M->>E: Request
    E->>M: Frozen context
    M->>V: Evidence
    V->>V: Check length, time and exact slice
    V->>P: Commit ID, ciphertext and audit
    P-->>V: New row
    V-->>D: WebSocket refresh
    D->>V: Authenticated notes request
    V-->>D: Current records
  else Rejected, duplicate or failed (failure health exposed)
    V->>V: Discard candidate
  end
  V-->>M: Done
  M-->>E: Release snapshot
```

### 3.4 · State chart

```mermaid
stateDiagram-v2
  [*] --> Buffered
  Buffered --> Overwritten : No trigger
  Buffered --> Pending : Trigger
  Pending --> Released : Reject or timeout
  Pending --> Requested : Accepted
  Requested --> Released : Timeout
  Requested --> Stored : Valid context and commit
  Stored --> Reviewed : Staff decision
  Reviewed --> Reviewed : Revised outcome
  Stored --> Removed : Expiry or administrator
  Reviewed --> Removed : Expiry or administrator
  Overwritten --> [*]
  Released --> [*]
  Removed --> [*]
```

### 3.5 · Screening flow chart

```mermaid
flowchart TD
 A[Read 500 ms PCM] --> B{Capture gap?}
 B -->|Yes| C[Reset ring and speech windows]
 B -->|No| D[Append to volatile ring and analyse VAD]
 D --> E{Speech or analysis level above -55 dBFS?}
 E -->|Yes| F[Overlapping YAMNet]
 F --> G{Broad concern or specialist breakage?}
 G -->|Yes| H[One second post-roll and freeze candidate]
 G -->|No| N[Continue capture]
 E -->|No| N
 D --> S{Opt-in semantic mode?}
 S -->|Yes| W[Bounded queue to isolated local ASR]
 W --> M{Phrase rule matched?}
 M -->|No| X[Discard text and window]
 M -->|Yes| P[Send utterance only; keep frozen pre-context in RAM]
 H --> Q[Bounded MQTT outbox]
 P --> Q
 Q --> V[Local server verification and staff review]
```


## Chapter 4 · System design

### 4.1 · System architecture

```mermaid
flowchart TB
  subgraph Edge[Edge process · laptop or future Pi 4]
  A[USB microphone or WAV] --> B[Volatile ring and acoustic screening]
  B --> S[Optional bounded local ASR and phrase rule]
  S -->|Matched utterance only| M
  end
  B <-->|Paired MQTT topics over mutual TLS| M[Private broker]
  subgraph Host[Local verification host]
  M <--> V[Verification worker]
  V --> L[Isolated local Whisper small and rules; deadline]
  L --> V
  V --> P[(PostgreSQL)]
  V --> F[FastAPI and WebSocket feed]
  F <--> P
  K[Separate evidence key] --> F
  K --> V
  end
  F <-->|HTTPS and WSS| D[Staff browser]
```

### 4.2 · Overall module diagram

```mermaid
flowchart LR
  W[listener.py] --> E[edge.py]
  E --> T[wire.py]
  T <--> V[verification_server.py]
  E --> I[inference.py]
  V --> I
  I --> B[verify.py]
  B --> N[notes and transcriber]
  B --> M[Historical Mizar comparator]
  V --> S[secure.py]
  S --> P[schema.sql]
  S <--> D[React dashboard]
```

### 4.3 · Database ERD

```mermaid
erDiagram
  cg_users ||--o{ cg_sessions : owns
  cg_seen ||--o| cg_notes : deduplicates
  cg_users {
    text username PK
    text role
    bytea salt
    bytea password_hash
  }
  cg_sessions {
    bytea digest PK
    text username FK
    timestamptz expires_at
  }
  cg_seen {
    text event_id PK
    timestamptz forget_after
  }
  cg_notes {
    bigint id PK
    text event_id FK
    float happened_at
    timestamptz expires_at
    text device
    text level
    text outcome
    bytea details
    bytea audio
  }
  cg_audit {
    bigint id PK
    timestamptz at
    text username
    text action
    bigint note_id
  }
  cg_settings {
    boolean singleton PK
    int retention_days
    text min_level
    bytea key_check
  }
```

Audit references are deliberately independent of staff and incident foreign keys so the history survives deletion. Settings form a single row. The precise constraints and types are in [schema.sql](../classguard/schema.sql).

### 4.4 · Class diagram

```mermaid
classDiagram
  Screen --> Silero
  Screen --> Yamnet
  Outbox --> Link : sends
  Processor --> Link : replies
  Processor --> Moment : constructs
  Processor --> IsolatedInference : invokes
  Processor --> Store : persists
  Processor --> Feed : publishes
  class Screen {
    feed(raw)
    reset()
  }
  class Outbox {
    offer(features, context)
    tick(link)
    receive(header, pcm)
  }
  class Link {
    send(kind)
    close()
  }
  class Processor {
    receive(header, pcm)
    handle(link, header, pcm, received)
    expire(now)
  }
  class Store {
    add()
    audio()
    review()
    delete()
    purge()
  }
  class IsolatedInference {
    warm()
    call(args)
    close()
  }
```

### 4.5 · User interface hierarchy

```mermaid
flowchart TD
  L[Staff sign-in] --> W[Staff workspace]
  W --> O[Overview]
  W --> I[Incidents]
  W --> A[Analytics]
  W --> H[System Health]
  W --> G[Audit Log · administrator]
  W --> P[Settings · administrator]
  I --> D[Evidence and review history]
  D --> R[Staff review]
  D --> X[Delete · administrator]
  O --> I
  W --> S[Sign out]
```

Synthetic interface screenshots are in [screenshots](screenshots/). They demonstrate UI behaviour and do not represent classroom observations.

## Chapter 5 · Implementation and integration

The edge reads 8,000 signed samples per block. Silero and the signal level decide when to run YAMNet. A candidate carries peak labels and a bounded excerpt. Keeping the longer prefix on the edge avoids sending it when the server rejects a candidate. This policy also excludes unremarkable speech before the language model can inspect its meaning.

The server separates MQTT callbacks from inference with a bounded queue. After a positive decision it checks the evidence window against the original event, converts the PCM into a WAV in memory, and commits encrypted evidence, the event ID and an audit entry in one transaction. The browser receives a refresh event and retrieves the latest authorised snapshot. The application sends a deletion refresh when the policy changes or an incident expires. [Architecture and interface contract](../ARCHITECTURE.md) and [access controls](SECURITY.md) give implementation details.

## Chapter 6 · Testing and evaluation

Use [the test register](../TESTING.md) and [model methods](MODELS.md) alongside the machine-readable results. Report separately what the acoustic gate forwarded, what each verifier inferred when given a clip directly and how quickly an accepted synthetic rule reached the browser. A single latency observation cannot show reliability. A false alarm count over one minute of repeated synthetic controls cannot predict classroom performance.

## Rendered figures

[01 Use cases](figures/01-use-cases.svg) · [02 Activity](figures/02-activity.svg) · [03 Sequence](figures/03-sequence.svg) · [04 State](figures/04-state.svg) · [05 Flow](figures/05-flow.svg) · [06 Architecture](figures/06-architecture.svg) · [07 Modules](figures/07-modules.svg) · [08 ERD](figures/08-erd.svg) · [09 Classes](figures/09-classes.svg) · [10 UI](figures/10-ui.svg)

## Dashboard release evidence

The redesigned workspace uses six sections and enforces administrator permissions on the server. PostgreSQL aggregates retained records and paginates incident and audit results. Review revisions prevent conflicting updates, and uncertain decisions remain unresolved. The browser fixture covered five viewport sizes, audio playback, role restrictions, notification deduplication, failed requests, recovery and session expiry. The 90-test regression suite passed. The screenshots show synthetic UI fixtures. The local detection demonstrations are recorded separately in the [test register](../TESTING.md). Physical hardware and classroom validation remain pending.

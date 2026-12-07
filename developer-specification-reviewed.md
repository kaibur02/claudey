# Persistent Digital Creature

**Developer handoff · Version 1.1 · 7 December 2026**

**Audience** Product, design, character art, engineering and QA.

Build a small, persistent world around one expressive creature. He can decide what to do, use real creative tools, remember what happened and leave something for the owner to discover. On Omarchy, the owner can open a browser window, see him working, receive a wave or typed message, and leave again while his world carries on locally.

## 1 Product direction and scope

| Status | Meaning |
|---|---|
| Confirmed | Directly requested in the source conversation or the handoff brief. |
| Proposed | A development decision, default or target the team can revise. |
| Optional | A later capability or research question. An owner decision or measured result determines whether it ships. |

**Owner requirements.** CR1 is a lightweight private world the owner can open and close on Omarchy while the creature continues to live there. CR2 is a cute custom character that chooses activities, opens his own apps and makes things. CR3 is awareness of a visit, a wave and typed communication. CR4 is a live settings cog for model assignments and request, token or runtime limits. CR5 is the option to use existing Claude, Codex or Gemini subscriptions where the provider permits the intended use. The owner also asked whether he could learn movement through simulation.

**Proposed MVP.** One owner, one original rig and a browser view into a small 3D home. A local daemon owns the world, with offline rules for movement, creative choices and memory. The first two apps are paint and a notebook. The owner can visit, type, export work, change settings and pause or stop activity. Local language models, cloud services, running generated programs and learned motion have independent release gates. A browser front end, a rigged GLB and these release boundaries are engineering choices for owner review.

**Scope boundary.** The creature works within his world and virtual apps. The MVP excludes desktop overlays, access to the owner’s Hyprland session, hosted operation and multiple owners. A later VM can isolate generated programs. Motivation, personality and feelings are simulated state that shapes behavior.

**Reference.** The [source conversation](chatgpt-conversation://6b164409-0284-83ec-a664-0793ec95e10d) covers the pivot from desktop interaction, learning and the custom body, the independent browser world, subscriptions and live customization. The team can start the offline slice when the owner approves this scope. Sections 16–18 identify decisions, implementation contracts and the first end-to-end fixture.

## 2 User stories and acceptance

All criteria below are proposed release checks. S01–S10 are MVP checks. S11–S13 apply when the corresponding capability is enabled.

| ID | Story | Acceptance |
|---|---|---|
| S01 | I can close the window and return later. | Close every viewer for 30 minutes with the daemon active. A seeded scenario makes durable progress on a project, then reconnect shows the latest state without replaying the greeting for each tab. |
| S02 | He wakes in the same world after a restart. | Stop and restart the daemon. Identity, saved props, inbox, artifacts and the last committed project step survive. Powered-off time produces zero ticks or cloud calls. |
| S03 | I want an expressive custom character. | The integrated original rig walks to the desk, sits and visibly starts a creative tool. On arrival it can turn and wave, then resume. Reduced-motion mode preserves the interaction cues. |
| S04 | He can choose and make things on his own. | Without owner prompts, seeded scenarios produce at least two distinct project choices and valid drawing and text files. The result is assembled through tool actions, linked to its project and exportable. |
| S05 | I can speak to him by typing and find what he left. | Submit a message, reload and see it once with its status. While away, the creature can persist an unread note with a valid artifact reference. One visible viewer can read and acknowledge it. |
| S06 | I can tune providers and budgets while he works. | Apply a route and cap change during activity. The next eligible dispatch uses the new revision and denies any reservation exceeding the cap. Identity, project and world remain usable. |
| S07 | I keep control of network use and billing. | Fresh install makes zero provider calls. Simulate expired login, quota exhaustion and absent quota fields. The route degrades locally or defers, shows the reason and opens no paid path. |
| S08 | I can see and interrupt what’s happening. | Inspect one logical run with role, route, reason, status, duration and usage provenance. Pause stops logical ticks and new jobs, and Stop fences late commits, reaps local workers and remains latched after restart. Reset returns to Paused. |
| S09 | My world and work belong to me. | Back up and restore into a fresh profile. Verify artifact digests, state revision and identity. Forget one memory and verify retrieval and derived summaries exclude it. A restored backup cannot reset a cloud budget or dispatch an old job. |
| S10 | His tools stay in his world. | Use malformed actions, hostile content and unsafe export fixtures. Capability checks reject invalid effects, browsing the world never exposes secrets, and the service rejects non-owner and cross-origin control attempts. |
| S11 | He can try a cloud tool I connected. | In an opt-in test with an eligible owner account, verify allowed tasks, cancellation, auth removal, limits and any billing controls. Keep routes with unresolved checks unavailable. |
| S12 | He can run creations on his own computer. | An enabled runner executes a benign project in an isolated workspace, preserves approved outputs and passes filesystem, egress and resource-boundary tests. |
| S13 | Learned movement improves how he moves. | A candidate controller passes the agreed holdout and CPU gates, runs offline and reverts to the baseline on failure without changing durable world or identity. |

## 3 System architecture and stack

```mermaid
flowchart LR
  subgraph Owner["Owner session"]
    UI["Browser viewer and settings"]
  end
  subgraph Host["Local trusted runtime"]
    API["Loopback HTTP and WebSocket"]
    CORE["World, scheduler and policy"]
    STORE["SQLite and local artifact store"]
    BROKER["Provider broker and budget ledger"]
  end
  subgraph Isolated["Restricted workers"]
    LOCAL["Local inference"]
    RUN["Creative runner, later"]
    CLI["Official provider tool profiles"]
  end
  CLOUD["Permitted provider services"]
  UI <-->|state and owner controls| API
  API <--> CORE
  CORE -->|durable state| STORE
  CORE <--> BROKER
  BROKER -->|task or inference| LOCAL
  BROKER -->|eligible bounded task| CLI
  BROKER -->|optional scoped inference adapter| CLOUD
  CLI -->|official sign-in| CLOUD
  BROKER -->|reserve and settle| STORE
  CORE -->|validated jobs| RUN
```

The daemon owns time, objects, presence transitions, graph of projects, permissions and durable effects. The browser interpolates animation and sends owner commands. The broker owns credentialed transports. A CLI task and a directly authorized inference request use different adapters. Both receive only the permitted context. The creative runner receives staged inputs. All proposed world changes, including provider outputs, return through validation by the daemon.

| Area | Proposed stack | Alternative and trigger |
|---|---|---|
| Client | TypeScript, Vite, React, Three.js, HTML controls and local assets | Godot if the team has strong game tooling needs and proves fast web startup, UI accessibility and daemon integration. |
| Daemon | Python with FastAPI, Pydantic, asyncio and one authoritative scheduler | TypeScript with Fastify for a one-language team. Rust if measured CPU or memory needs justify the delivery cost. |
| World | Fixed-step kinematic navigation and interaction state on the server. Three.js renders skinned GLB from Blender. | Add server-side MuJoCo for learned contact or articulated physics. Keep the initial semantics stable. |
| State | SQLite WAL, versioned migrations, FTS5 if available and hashed local files | PostgreSQL and object storage only if a future multi-user design requires them. |
| Inference | Deterministic baseline, optional Ollama localhost integration and provider plugins | llama.cpp for tighter local control. Agree a model only after measuring hardware, licenses and structured-output success. |
| Runtime | systemd user unit on Omarchy, restricted worker processes and an optional isolated runner | A full VM for higher-risk code execution if the isolation review or threat model requires it. A VM is independent of the world UI. |

**Repository layout.** Use `apps/viewer`, `services/worldd`, `services/runner`, `packages/contracts`, `assets/character`, `training`, `ops` and `tests/fixtures`. Keep vendor-specific code out of simulation and persistence. Generate browser contract types from the versioned schemas. Pin dependencies, ship the lockfiles and bundle browser assets for offline use.

## 4 World clock and presentation

**World state.** Use stable object and station IDs, transforms, collision or navigation descriptors, affordances and interaction preconditions. Seed one room with a desk PC, easel and rest area plus inspectable props. The character can navigate to an affordance, reserve it, enter and exit its animation and perform a tool action. The visible virtual PC represents actual project and tool state. Room décor stores validated placement and asset IDs. The owner can inspect what is happening without becoming the creature’s input device.

**Timing.** Start with a 20 Hz fixed server step while observed, up to 10 Hz state deltas and browser interpolation. These are tuning targets. Use a monotonic clock for run deadlines. Store world ticks and UTC timestamps with separate semantics. Bound catch-up after stalls and skip powered-off or suspended time. Headless routine progress uses coarse logical events and scheduled wakeups, with detailed stepping only for active movement or interactions. Persist transitions at durable steps instead of recording every pose.

| Mode or signal | Runtime behavior |
|---|---|
| Observed | At least one authenticated visible viewer lease. Full viewport presentation and normal logical simulation. |
| Unobserved | No visible viewer lease. Continue active work and decisions at profile cadence. Browser rendering stops with hidden or closed viewers. |
| Low power | Reduce wakeups and high-detail movement. Preserve correctness of ongoing jobs and presence. |
| Sleep | Keep state saved and wake for configured events, time or a user action. A creature resting in the world is separate from this runtime mode. |
| Paused | Freeze ticks and dispatch. Fence active jobs and request cancellation. Keep the service, viewer and inbox responsive. Resume scheduling from the last committed step on explicit owner request. |
| Stopped | Emergency latch for this world and its workers. Cancel its process trees, preserve evidence of uncertain remote effects and persist the latch across service restart. Only an owner reset releases it. |

**Presence.** The viewer sends visibility and authenticated heartbeats. Start with one lease per browser tab, a 5-second heartbeat and a 15-second expiry. Hidden tabs release their visible lease. Expiry handles abrupt browser closure. Landing on a visible world drives a debounced zero-to-one observer transition, wave intent and optional greeting, with a configurable cooldown. One-to-zero is debounced for reconnects. Hidden tabs may sync incrementally and request a fresh state on visibility. This reports view availability using browser signals. No camera, screen capture or system-wide input monitoring is needed.

**Suspend and recovery.** Disconnecting the last tab changes observation state. A stopped or suspended daemon stops progression. On wake, expire old leases, reconcile interrupted jobs, resume from durable steps and send a fresh render snapshot. Expire leases after suspend even if the monotonic clock excludes sleep. Restore a persisted Pause or Stop before accepting work. Collapsing missed wakeups into one decision avoids bursts on return.

## 5 Character and optional motor learning

**Art handoff.** Deliver original Blender source, textured GLB, rig manifest, license/provenance and preview poses. Define local axes, scale in metres, collision capsule, named sockets for eye gaze, hands and seat anchors, skeleton and normalized face controls. Agree the visual silhouette, proportions and expressions with the owner. Use simple environmental colliders and foot or hand IK where it improves contact. Keep secondary ears, tail or fur motion cosmetic. Validate exported joints, material and clip names in CI.

**Baseline controller.** Implement idle, walk, turn, sit, work, look and wave with clip blending, navigation waypoints and interaction markers. Bound recovery for blocked paths and unreachable stations. A greeting temporarily interrupts the animation layer when safe and work resumes from its logical step. When WebGL is unavailable, the HTML activity summary, inbox, settings and Stop control remain usable. Reduced motion gives a text arrival cue and keeps the owner’s keyboard focus.

**Optional learned branch.** The source discussion requested training in simulation and mentioned walking, jumping, climbing, grasping, recovery and target interaction. Begin with one measurable skill such as locomotion or stepping onto a low platform. Build a MuJoCo MJCF approximation with masses, joints, limits and contacts matched to the visual rig. Train offline in Gymnasium using PyTorch and a PPO implementation. Use reference motions when helpful and randomize friction, object pose and sensor noise. Compare recovery, energy, stability, tracked pose and goal success on frozen seeds against the kinematic or IK baseline.

**Runtime contract.** Keep `MotorController.step(observation, intent, dt) -> jointTargets` versioned. Observations use joint positions, velocities, contacts and relative targets. Actions are bounded targets for local control. Map joint output to the visual rig without letting a policy alter project, memory or entitlement state. Export a candidate to ONNX where runtime parity and latency are proven. Keep a compatible baseline beside each policy and fall back on invalid outputs, repeated falls, timeouts or incompatible assets. Log version and fallback reason.

**Proposed research gate.** Before integrating, agree an evaluation set and user-approved compute budget. Initial targets are at least 95% task completion and no joint limit violations on holdout runs, plus a measurable motion-quality improvement and p95 inference under 5 ms on the reference CPU. Freeze a common task, initial conditions, evaluator and seed list before training. Score both controllers in the same runtime evaluator and review anonymized clips with the owner. Sign off thresholds on the reference rig and hardware. Learning new habits uses the memory layer throughout. Model-weight updates are an offline research task.

## 6 Autonomy and memory

```mermaid
flowchart LR
  EVENT["Wake event or timer"] --> OBS["Observe bounded world context"]
  OBS --> CHOOSE["Choose or resume a project"]
  CHOOSE --> GATE{"Valid and within policy?"}
  GATE -->|yes| ACT["Execute bounded tool step"]
  GATE -->|no| WAIT["Use local behavior or defer"]
  ACT --> SAVE["Commit outcome and update memory"]
  SAVE --> EVENT
  WAIT --> EVENT
```

**Schedule intention-level thinking.** Wake on an inbox message, meaningful world change, job terminal event or deadline. Coalesce noisy events and schedule one active autonomous project initially. Rank candidate goals using owner-assigned traits, simulated energy, curiosity, novelty, prior outcomes and interruption cost. Local rules keep him moving, resting or resuming underway work. Optional language-model decisions propose bounded steps when they add value. As a proposed initial profile, revisit autonomous goals about every 15 minutes while awake, with minimum intervals, jitter and ceilings. Presence and motion never require cloud calls.

**Execution.** Give the planner a bounded observation, current goals, selected memories and allowed action schemas. Validate output against schema, action registry, capabilities, target versions and live policy. The scheduler checkpoints step cursors and idempotency keys. Cap attempts, time and work per project step. Back off on repeated failure, defer or choose another activity, and surface why in the journal. A failed run preserves the previous artifact revision. Recent activity shows reason codes and short outcome summaries. Save the chosen goal and its evidence before executing it so a restart can resume its cursor.

**Identity and learning.** Store a permanent creature ID, versioned owner profile, learned preferences with evidence and reversible confidence, temporary motivation or energy, and short-term working state. Episodes record outcomes, owner feedback and provenance. Start retrieval with recency, relevance and FTS when available. Schedule low-frequency reflections with source references and a cap. Reflection updates learned preferences through validated writes. Skill records hold reusable recipes with version, inputs, success evidence and permission scope. Promote safe recipes after validation. Generated code stays an artifact until runner and review gates apply.

**Variation check.** Across fixed test seeds, compare activity diversity, duplicate goals, completed project steps and cost. Test a painting technique or user preference carried into a second project. Keep behavioral rules available with zero provider access so the world remains usable during outages and when the owner chooses offline.

## 7 Creative tools and owner interaction

| Surface | MVP and later capability |
|---|---|
| Paint and gallery | MVP. Bounded strokes, shapes, palette, layers and undo by version. Save editable drawing JSON and export PNG. Optional SVG is sanitized or delivered as a download. Display a saved image in the room. |
| Notebook and diary | MVP. Write and edit plain text or Markdown with revision history. Keep private diary activity distinct from messages the creature elects to share. |
| File browser | MVP. Inspect creature-owned projects, versions and artifacts. Export explicit selections with safe names, data types and digests. |
| Inbox and conversation | MVP. Persistent inbound and outbound typed messages, unread state and optional attachment references. Acknowledge promptly, indicate deferred responses and queue independent notes when the owner is away. |
| Workshop, library, music | Later. Place or assemble approved props, read imported reference material and write a small musical score, with standard exports such as MIDI as appropriate. |
| Code editor and virtual terminal | Later. Create files and projects such as games and small applications. Execute generated programs as untrusted code in a gated, resource-limited worker. Review previews safely and export chosen files. |
| Optional research | Later. Use a user-enabled read-only source broker, approved URLs or document imports, and provenance. Retrieved content enters the same untrusted-data boundary as any artifact. |

**Tool boundary.** An app consists of typed commands and persisted content. Example actions include opening the paint app at an affordance, applying a limited batch of strokes and saving a specific revision. Tool success changes actual state and can produce a genuine file. Give selections and milestones room to emerge from intent, project history and tools. Avoid canned narratives as acceptance evidence.

**Atomic effects.** Each action carries an idempotency key and a target revision. Stage binary outputs privately, validate type, size and digest, and publish the immutable file durably before committing its metadata, action result and outbox event in SQLite. Reap unreferenced files only after a grace period and outside a backup lease. Retry from the committed action outcome. External operations without idempotency remain uncertain after loss of acknowledgement and require reconciliation.

**Owner UI.** Provide a world view, inbox, gallery and small settings cog. Display the current activity, pause state and last saved status. Present stalled or delayed replies near the relevant message. Device-level notifications, voice and presence-based OS integration stay optional and require separate settings.

## 8 Provider decision and subscription eligibility

**Documentation checked 7 December 2026.** Account entitlements, local compatibility and end-to-end behavior still need owner-authorized tests. A supported headless command establishes an integration surface. Check eligibility for the task, account and deployment before enabling it. The offline build can ship independently. Section 17 defines how to qualify a route.

### Local and OpenAI Codex

**Local default.** Deterministic behavior works with no model installed. Optional Ollama calls use a verified local endpoint, a locally present model, schema-shaped output and no cloud model alias. Probe model, GPU and context availability. Meter actual runtime and classify unsupported token fields. Document licenses and guard against a first-run auto-download. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

**Codex task adapter.** Use the official local CLI and owner ChatGPT sign-in for bounded creative coding jobs. Non-interactive mode supports JSON events and structured results. For the monitor, Codex App Server documents `account/rateLimits/read` for provider windows and `account/usage/read` for account activity, including nullable fields. Preserve field scope and timestamp. ChatGPT and Codex are moving to shared allowances on Plus, Pro and Business. Owner use elsewhere can change a snapshot. [Non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode), [authentication](https://learn.chatgpt.com/docs/auth), [App Server](https://learn.chatgpt.com/docs/app-server), [allowances](https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-usage-limits)

**OpenAI inference.** The Sign in with ChatGPT preview covers eligible locally hosted and open-source integrations. Register the installation, obtain the user’s plan-usage scope and keep credentials in that adapter. The Responses preview requires streaming and disables server storage. It rejects `max_output_tokens`. A hard token ceiling therefore requires another proven upper bound or an ineligible-route result. Standard API-key billing is a separate opt-in. [Integration guide](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt), [scope and registration](https://developers.openai.com/siwc/token-sharing-open-source), [preview limits](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)

### Anthropic Claude and Google Gemini

**Claude task adapter.** Anthropic documents plan usage for signed-in Claude Code print mode and the Agent SDK. The owner may sign into the unmodified Claude Code binary. Published limits assume ordinary individual use. Keep unattended jobs off pending qualification. Developers offering Claude capabilities must respect Anthropic’s product, credential and hosting conditions. Use Console/API-key or supported cloud authentication for product inference. Linked monthly API credits on eligible Max, Ultra and Team plans are a separate billing path. The SDK’s USD cost field is a client estimate and can include earlier turns in a resumed session. [Legal and authentication](https://code.claude.com/docs/en/legal-and-compliance), [plan and API credits](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan), [cost accounting](https://code.claude.com/docs/en/agent-sdk/cost-tracking)

**Gemini task adapter.** Individual Gemini CLI service ended on 18 June 2026 for Pro, Ultra and free individual accounts. Google permits another harness to delegate discrete jobs to the unmodified Antigravity CLI in headless mode. Google prohibits using it as a raw model proxy or sharing individual entitlements. Keep planning, chat and reflection off this route. Direct inference requires a separate eligible API route. Read a terminal result’s usage once. Its native `/usage` panel displays account quota interactively. In strict mode verify the owner’s credit overage setting is Never. [Migration](https://github.com/google-gemini/gemini-cli/discussions/28017), [FAQ](https://antigravity.google/docs/faq/), [terms](https://antigravity.google/terms/), [headless results](https://antigravity.google/docs/cli/headless/), [quota view](https://antigravity.google/docs/cli/commands/usage/), [overages](https://antigravity.google/docs/plans/)

## 9 Routing live settings and usage controls

**Adapter contract.** Each adapter declares `kind: inference | task`, supported roles, auth mode, allowed tool surfaces, usage fields, limit and charge visibility, cancellation support and approved policy version. Expose `discover`, `run`, `cancel` and optional `readAllowance`. Return structured output and a normalized terminal status. Enable autonomous dispatch only when the permitted task scope, data boundary, cancellation and billing controls are verified. Use opt-in smoke tests for each pinned adapter release. Block unknown versions until requalification.

**Routing.** Use role IDs such as `planning`, `dialogue`, `reflection`, `creative_design` and `creative_code_task`. Match by role, mode, tool permission, auth and owner fallback order. Ineligible or exhausted routes fall back to local rules or an eligible local model, or defer the job. Surface auth, quota, timeout, upstream failure, cancellation and validation errors. Do not cycle accounts or providers to bypass restrictions. Use capped backoff and documented reset signals. Recurring cloud jobs start off and require explicit opt-in within accepted provider scope.

**Settings cog.** Use a versioned configuration transaction and a change event. Routes, personality sliders, frequency, provider-scoped context and reasoning options apply from the next relevant decision. Revoked permissions, Stop and newly disallowed paid execution block commits immediately and cancel affected jobs. Other in-flight runs may finish within their existing reservation. Display unsupported controls as unavailable with the reason. Propose profiles Offline, Eco, Balanced, Creative, Sleep and Custom, plus an explicit maximum-autonomy preset if requested. Expose memory retention and reflection frequency, CPU and memory budgets, rendering quality, presence and notifications. Put physical world changes behind a safe checkpoint and reload only the rig for an incompatible motor controller. Optional tuning includes gravity, time speed, appearance, voice and machine-state profile switching.

**Enforcement.** Reserve attempt and concurrency slots transactionally before dispatch. Proposed defaults are zero cloud calls, at most one enabled cloud job in flight and a 90-second cloud attempt ceiling, all configurable within policy. Count dispatched attempts even when an upstream call may have failed. Reserve enforceable upper bounds for tokens or cost when available, reconcile reported usage and conservatively retain uncertain consumption after a crash. For routes without a verified upper bound, label token/cost caps advisory and block them in strict mode. For a rolling runtime cap, reserve the full local deadline, debit measured worker time and retain the bound on an unknown result. Expose the cumulative runtime cap separately from a per-attempt deadline. Store rolling hour, day and week counters on UTC timestamps and display dates in the owner’s time zone. Protect counters against backward clock jumps.

**Dashboard and paid safeguards.** Show locally counted attempts and times, provider-reported values with provenance, clearly marked estimates and unknown values. Show snapshot timestamps and provider-managed settings links. Account-level allowance can be shared with manual use, unavailable, incomplete or stale. Never present an exact remaining balance derived from app counters. A single CLI job may fan out into multiple provider requests. Keep API use and credit purchases off by default. Check account-side paid credits or overages independently, and leave the route disabled in strict no-charge mode if automatic debit cannot be ruled out. An opt-in paid route shows its billing mode, cap and loss-of-visibility behavior. Local timeouts bound worker time only. [OpenAI credits](https://help.openai.com/en/articles/12642688-using-credits-for-flexible-usage-in-chatgpt-personal-plans), [Claude usage limits](https://support.claude.com/en/articles/14552983-models-usage-and-limits-in-claude-code), [Antigravity quotas](https://antigravity.google/docs/cli/commands/usage/), [Antigravity overage settings](https://antigravity.google/docs/plans/)

## 10 Durable state and recovery

| Entity | Key fields and behavior |
|---|---|
| `worlds`, `snapshots`, `events` | World and creature IDs, versioned seed and rules, tick, snapshot sequence, state hash and monotonic durable event number. |
| `creatures`, `memories`, `skills` | Permanent identity, profile revision, explicit memory provenance, confidence, privacy and retention. Store recipe versions, test outcomes and capabilities. |
| `projects`, `actions`, `jobs` | Goal and progress, target revision, idempotency key, lease, deadlines, attempt count and durable effects. Terminal states include failed, cancelled and outcome unknown. |
| `artifacts`, `artifact_versions` | Owner/project references, kind, safe filename, digest, path derived from digest, size, provenance and timestamps. |
| `messages`, `reading_state` | Owner and creature roles, body, thread, attached artifact IDs, client idempotency ID, delivery and read indicators. |
| `settings_versions`, `reservations`, `runs` | Active config version, route, policy, attempt reservation, timestamps, billed vs estimated values, terminal reason and usage source. |
| `outbox`, `audit` | Transactional feed with replay cursor. Redacted records for changes in permissions, modes, provider access and stop or restore events. |

**Durable writes.** Use one logical transaction writer, foreign keys, a busy timeout and WAL with synchronous=FULL for acknowledged durable writes, subject to a power-loss test on the chosen filesystem. Append important effects and checkpoint state. Do not promise cross-platform deterministic floating-point replay for physics. Use bounded pose streams outside the durable cursor. Maintain an idempotency index with owner, operation and key, and reject reuse with a different payload. Give each restored timeline a new stream epoch. An old cursor forces a fresh snapshot even when its sequence number exists in the new timeline. Migrations validate first and produce a rollback backup. Training and inference runtimes may be replaced without changing creature IDs or asset history.

**Crash cases.** Reclaim expired leases with a fencing token. Reconcile interrupted or uncertain provider or job effects before retrying and keep their reservations conservative. Restore a checkpoint plus its ordered durable tail, then initialize physics safely and publish a new view snapshot. Enforce unique keys on (world, epoch, seq), (world, operation, idempotency key), (artifact, revision) and (attempt ID, settlement kind). Keep the state mutation, outbox insert and action record in the same transaction. Rebuild derived indexes when required. A corrupted database prompts restoration from a verified backup. Avoid pretending a new seeded world is recovered data.

**Backups and privacy.** Snapshot SQLite with the online backup API and pin all referenced immutable artifacts until the manifest and hashes verify. Include schema version and an explicit export manifest. Exclude credentials, caches and transient service leases. Restore into a stopped, offline profile and verify checksums, schema, identity and references before switching. Discard stale sessions, leases, pending dispatches and provider connections. Reconcile any post-backup consumption from an independent ledger, or hold each affected route until all unverified budget windows expire. Gate a fresh provider connection on that result. Never restart an external operation from a backup. Expose deletions and export to the owner. Cascade deletions through retrieval indexes and derived summaries. Backups follow their own retention and deletion controls. Suggested starting default is seven local rotating backups, subject to disk and privacy review. [SQLite backup API](https://www.sqlite.org/backup.html)

## 11 Interfaces and data contracts

Use `/v1` endpoints on one local origin. JSON schemas carry `schemaVersion`. Times are ISO 8601 UTC unless a numeric duration is explicit. IDs are opaque. Pose positions are metres and rotations are normalized quaternions. Mutating commands use an `Idempotency-Key`. Conditional resource writes use `If-Match`. Section 18 specifies retries, subscriptions and the control-plane fixtures.

| Surface | Contract |
|---|---|
| `GET /v1/world`, `GET /v1/events?epoch=&afterSeq=` | Consistent boot snapshot includes revision and durable cursor. Event replay is ordered. Return a resync signal if compaction removed the cursor. |
| `WS /v1/live` | Authenticated presence, snapshots, durable events and best-effort poses. Durable sequence numbers differ from lossy pose tick. Clients deduplicate and reconnect with backoff. |
| `GET /v1/settings`, `PATCH /v1/settings` | GET returns the active revision as an ETag and lists available capabilities. Validate, commit and broadcast. A stale `If-Match` returns 412 with current revision. |
| `POST /v1/world/mode`, `POST /v1/world/stop` | Idempotent pause, resume and stop controls. Stop latches and returns an operation ID. POST to the mode endpoint with `mode=reset_stop` clears the latch into Paused. Resume is a separate mode command. Track cancellation through the operation endpoint. |
| `GET/POST /v1/messages`, `POST /v1/messages/{id}/read` | Cursor-paginated inbox, typed text and optional artifact IDs. Return committed message ID and status before scheduling a response. |
| `GET /v1/artifacts`, `GET /v1/artifacts/{id}/download` | Scoped lists and safe downloads with MIME, size and digest. Resolve through IDs, cap size and serve unsafe types as attachments. |
| `GET /v1/runs`, `GET /v1/providers`, `GET /v1/operations/{id}` | Authenticated run, connection and stop-operation status. `GET /healthz` returns a minimal process-ready signal. |

**Representative records.** The following examples are interface proposals. During the first sprint, turn them into JSON Schema, OpenAPI and compatibility fixtures.

```json
{"schemaVersion":1,"epoch":"e7","seq":452,"tick":8900,
 "type":"artifact.saved","at":"2026-12-07T06:20:00Z",
 "data":{"projectId":"p1","artifactId":"a2","version":3}}
```

```json
{"schemaVersion":1,"requestId":"r1","role":"creative_design",
 "settingsRevision":12,"projectId":"p1","deadlineMs":90000,
 "allowedActions":["paint.add_strokes"],"contextRef":"ctx1"}
```

```json
{"schemaVersion":1,"type":"paint.add_strokes","actionId":"ac8",
 "expectedRevision":2,"targetId":"a2",
 "args":{"strokes":[{"points":[[0.2,0.3],[0.3,0.5]],"color":"#453F90"}]}}
```

```json
{"schemaVersion":1,"requestId":"r1","status":"succeeded",
 "usage":{"attempts":1,"wallMs":4500,"inputTokens":null,
  "outputTokens":null,"tokenSource":"unknown","costMicros":null,
  "currency":null,"costSource":"unknown"},
 "allowance":{"status":"unavailable","asOf":null},"resultRef":"out1"}
```

## 12 Isolation security and privacy

Trust the installed owner UI, gateway, daemon, policy validator and store. Assume the logged-in OS account and kernel are trusted. Loopback alone cannot identify the owner, and a compromised owner account can read local files. Treat all model output, user-imported documents, artifacts, runner results and future research responses as data. Only the daemon can change world state. Permissions apply at dispatch and commit, with version fencing for late results.

| Threat or boundary | Required control |
|---|---|
| Browser and local access | Bind only to loopback and validate allowed Host and Origin. Bootstrap an expiring owner session with a one-time secret excluded from URLs and logs, or use a local launcher handshake. Exchange a short-lived, single-use launcher code by same-origin POST. Keep the bootstrap code in launcher memory or show it for manual entry. Use a host-only HttpOnly SameSite=Strict session cookie and a CSRF token on mutations. Authenticate WebSocket upgrades, bound frame size and apply content security policy. |
| Credential boundary | Use official sign-in in the provider’s isolated profile. Broker stores opaque connection IDs and allowed metadata. Only the designated credentialed adapter can read its own authentication state. Exclude secrets, auth files, agent sockets and keyrings from the browser, creative tools and generated programs. Use approved secret storage for separately configured API keys. |
| Provider process | Pin an official binary, use isolated workspaces and minimal environment, control egress by provider profile and disable external plugins, hooks, user config and tools wherever feasible. Block enablement if allowed side effects, credentials or host access cannot be verified. Sanitize all outputs. |
| Creative runner | Network off by default. Separate disposable worker identity and workspace, no host home, browser profile, sockets, mounts or devices. Use scoped read-only input and write-only staging, restricted syscalls, limits for child processes, disk, memory, CPU and deadline, and kill the full job on cancellation. |
| File and content handling | Reject traversal, special files, links and oversized output. Serve untrusted HTML, JS and interactive previews on an isolated origin with a restrictive sandbox and no credentials or egress. Sanitize displayable markup. Require explicit owner export and never execute exports on the host. |
| Prompt injection and privacy | Context is allowlisted by role, size and data category. Audit allowed categories and byte counts per external attempt. Redact sensitive input from logs. Retrieved text cannot grant permissions or trigger external actions directly. Cloud input excludes private memories and imported files by default. Show what categories a route may send. Disable background telemetry by default and redact errors and logs. |

**Runner decision gate.** Evaluate rootless Podman with cgroup limits, immutable images and `--network none` for bounded benign code. When isolation requirements exceed the demonstrated rootless boundary, use a VM with no shared home or host sockets. No raw terminal access on the host. No lane for arbitrary autonomous internet activity, security probing or execution outside the creature’s workspace.

**Stop behavior.** Freeze dispatch and revoke jobs’ ability to commit in one transaction. Cancel local provider and runner process groups or cgroups, reap descendants, report uncertain remote state and checkpoint. The owner resets the Stop latch to Paused, reviews uncertain runs and explicitly resumes. A prior permission decision cannot authorize a late completion after a stop or revocation. [Podman run manual](https://docs.podman.io/en/latest/markdown/podman-run.1.html), [Arch resource control manual](https://man.archlinux.org/man/systemd.resource-control.5)

## 13 Deployment and operational ownership

**Installation.** Package a versioned local release with static frontend, daemon and migration tools. Use an explicit per-user installation plus service start. Place mutable files under XDG directories such as `$XDG_DATA_HOME/digital-creature` and `$XDG_CONFIG_HOME/digital-creature` and sockets under `$XDG_RUNTIME_DIR`. Provide a menu or desktop launcher for the loopback viewer. Set restrictive file modes. Ship a foreground developer mode and fixtures with no real keys or provider calls.

**Service.** Run the daemon independently of the browser using a systemd user unit. Make start on login opt-in and document any enabled unit in Service Tracker on the owner’s machine. Avoid enabling user lingering by default. Browser close keeps an active daemon running. Logout can end the user service depending on session configuration. Suspend, shutdown and service stop end progression until the service resumes. Requiring availability beyond those boundaries is a separate deployment decision.

**Capabilities and upgrades.** Check browser WebGL support, target system cgroups, SQLite features, disk space, local runtime availability and optional sandbox compatibility. Use separate worker limits and reserve enough memory and CPU for the daemon to answer Stop and save state under load. Validate limits in the actual user service. Use offline deterministic startup even if optional components are unavailable. Pin versioned assets and adapters, retain a verified backup before migrations, and define version rollback with restore when a migration is irreversible. Export data before uninstalling, preserve it by default and provide deliberate purge.

**Operate.** The authenticated status page reports service state and the last successful checkpoint. Where relevant, track event lag, last active tick, disk use, denial counts, job failures, provider availability and backup age. Logs rotate locally and use redacted IDs. On disk full, stop new world mutations and dispatch, cancel active workers, expose read-only recovery status and resume only after space and a successful checkpoint. Document manual stop, authentication recovery and upgrade rollback. A paid or isolated capability fails independently.

**Performance targets to validate.** On the user’s reference PC, propose p95 first usable view under 3 seconds after opening an already running service, p95 visible local command acknowledgement under 250 ms, and an observed 30 fps floor in the shipped room at 1080p. In a 30-minute unobserved soak with inference and runner workloads idle, target average CPU below 2% of one core and daemon RSS below 250 MiB. Record hardware and browser, and benchmark local model and runner budgets separately. Measure wakeups, GPU use and latency under the Creative profile before setting release targets.

## 14 Testing and release gates

| Coverage | Evidence required |
|---|---|
| Simulation and lifecycle | Seeded fixtures for reachability, interaction, arrival transitions, clock behavior and low power. Test hidden tabs, duplicate tabs, abrupt close, suspend and actual Omarchy logout/login. |
| Data durability | Fault inject between file staging, commit and notification. Cover duplicate commands, replay gaps, stale settings, lost leases, process kill, disk full, schema upgrades and restore with checksum verification. |
| Autonomous behavior | Headless scenario replay with mock providers, seeded variation, feedback carryover, interrupted project recovery and cost measurements. Report goal diversity and real artifacts rather than only output text. |
| Providers | Offline contract mocks for protocol drift, malformed output, timeout, cancellation, rate limiting and unknown usage. Opt-in tests on the owner’s account only. Record versions, roles, billing controls, visibility and dates. |
| Security and runner | Negative tests for browser auth, CSRF, origin validation, input sizes, late permissions, hostile tool outputs, mounts, process cleanup, egress and secrets. Verify pause/stop with simultaneous jobs. |
| UI and art | Playwright on supported Chromium and Firefox builds, accessibility checks, reduced motion, custom rig asset lint, export validation and owner review of silhouette and expressive interaction. |
| Performance and operations | Record a 30-minute headless baseline and a 24-hour soak with browser disconnects, local failures, upgrade and backup. Release with a manual install, restart and restore check on Omarchy. |

**MVP release demo.** Open the world, type a message, watch the original creature wave, then change a route and limit from the settings cog. Close the view and let the creature independently create work. Reopen, inspect the summary and saved artifact, export it, then restart the daemon and verify continuity. Repeat offline. Demo evidence includes the acceptance matrix, artifact hashes, usage ledger and verified restore. Keep cloud and runner releases behind their respective S11 and S12 gates.

**Team deliverables.** Publish the app and signed or checksummed release artifacts, owner setup and restore instructions, generated interface definitions, required or optional capabilities, third-party and asset licenses, reproducible tests and the acceptance report. Avoid promising provider compatibility for configurations the team has not tested.

## 15 Milestones and prioritized backlog

| Milestone | Exit and validation |
|---|---|
| M0 · Foundations | Confirm reference machine, art brief and owner priorities. Land skeleton repo, clock and schema decisions, fixture daemon, minimal viewer and privacy threat review. Begin policy checks without credentials. |
| M1 · Living room slice | Run headless service and browser viewer with reconnect, meaningful object interaction, simple original rig and stable identity. Verify launch, restart and presence. |
| M2 · Local MVP | Ship autonomous art and writing, persistent messages, artifact exports, live settings, quotas, diagnostics and backup. Pass S01–S10. |
| M3 · Expanded creative work | Release eligible provider adapters independently after S11. Release isolated code/workshop capabilities after S12 and security review. |
| M4 · Motor research and world expansion | Benchmark motor candidates and run S13. Improve tools, library, composition and room expansion based on owner feedback. |

| Priority and owner | Work and completion condition |
|---|---|
| P0 · Platform · E01 | Create repo, locked toolchain and CI, then boot offline fixture daemon and browser. M0. |
| P0 · Backend · E02 | Implement schemas, single writer, checkpoints, outbox, mode controls and restore tests. Depends on E01. S01, S02, S09. |
| P0 · Client and art · E03 | Build room, camera and interaction anchors. Integrate original Blender/GLB rig and accessible presentation. Depends on E01. S03. |
| P0 · Client and backend · E04 | Implement reconnect and viewer leases, interaction gestures, typed inbox and message idempotency. Depends on E02–E03. S03, S05. |
| P0 · Agent and backend · E05 | Deliver seeded autonomy, episodic memory, real paint and notebook commands, artifact gallery and export. Depends on E02–E03. S04, S09. |
| P0 · Platform and UI · E06 | Deliver revisioned settings, local route and job ledger, visibility, hard limits and stop fencing. Depends on E02. S06–S08. |
| P0 · Security and QA · E07 | Validate service ownership, origin/auth, artifact safety, crash recovery and Omarchy install. Runs with E02–E06. S01–S10. |
| P1 · Integrations · E08 | Add local-model probe and opt-in provider adapters. Record policy, account, isolation and charge evidence per provider. Depends on E06–E07. S11. |
| P1 · Platform and creative tools · E09 | Add isolated virtual computer runner and safe previews. Gate research independently. Depends on E05–E07. S12. |
| P2 · Character and ML · E10 | Build motor research environment, compare offline candidate with baseline, and integrate only after measurable gain. Depends on E03 and hardware agreement. S13. |

**First sprint.** Assign E01 and the E02 state/clock spike to platform and backend. Start E03’s rig and room brief alongside them. QA can specify S01, S02 and S10 as executable fixtures from the outset. Integrations can collect provider eligibility evidence while the local slice proceeds.

## 16 Open decisions and assumptions

| Decision | Proposed assumption or unresolved question |
|---|---|
| D01 · Product and art · M0 | One local owner and creature. Confirm name, species, art direction, movement style, room layout and whether the first release needs voice. |
| D02 · Platform · M0 | Confirm CPU, RAM, GPU, cgroup support, browser versions, disk budget and practical idle targets on the owner’s Omarchy PC. Choose optional local model after benchmarking. |
| D03 · Product · M1 | Choose what happens when away for hours, at logout or after suspend. Default to local activity while the daemon runs and skip elapsed off time. |
| D04 · Product and privacy · M1 | Agree message frequency, quiet hours, diary visibility, export and retention. Decide what context may be sent to each provider. |
| D05 · Integrations · before M3 | Verify exact region, plan and provider versions. Confirm eligible delegated job use, supported authentication and billing controls. If public or commercial distribution is desired, review the provider terms again. |
| D06 · Security · before M3 | Decide which programming languages and project inputs the runner supports, rootless container or VM, whether network research is needed and how the owner approves exports. |
| D07 · Art and ML · before M4 | Pick a movement skill, training budget, quality metric and hardware. Preserve a compatible baseline on every release. |
| D08 · Owner and delivery lead · M0 | Confirm team availability, delivery budget and target milestone date. Approve M0–M2 independently of subscriptions, executing generated programs and motor training. Size M3/M4 after their spikes. |

**Traceability.** CR1 maps to S01–S02 and E01–E02. CR2 maps to S03–S04 and E03–E05, with S13 and E10 for learned motor control. CR3 maps to S03 and S05 via E04. CR4 maps to S06 and S08 via E06. CR5 maps to S07 and S11 via E06–E08. Data ownership and isolation map to S09, S10 and S12 via E02, E05, E07 and E09.

**Research and platform references.** The source discussion drew inspiration from [Generative Agents](https://arxiv.org/abs/2304.03442) and [Voyager](https://voyager.minedojo.org/). Relevant implementation references include [Three.js GLTFLoader](https://threejs.org/docs/pages/GLTFLoader.html), [MuJoCo Python bindings](https://mujoco.readthedocs.io/en/stable/python.html) and [Gymnasium](https://gymnasium.farama.org/). Recheck release-specific platform, library and provider behavior when pinning dependencies.

**Implementation status.** This is a proposed build specification. The first sprint can begin with the offline slice. The remaining release evidence includes the reference machine benchmark, owner-approved rig, recovery drill and provider qualification records.

## 17 Provider qualification and accounting

A route qualifies for a specific installation, role and billing mode. The integrations owner records provider, adapter and binary version, official source and review date, account/workspace type, region, login method, task scope, allowed context, tool isolation, cancellation behavior and observed usage fields. Record billing settings and owner consent without storing secrets. Section 8 reports the documentation review. Account and runtime tests remain pending.

| Candidate | Initial qualification decision |
|---|---|
| Local rules or Ollama | Rules are the MVP default. For optional inference, disable cloud features, restrict the endpoint to the local service and prove a preinstalled model answers with external egress blocked. Test a missing model without downloading one. |
| Codex personal task | Submit one owner-approved creative coding task using the official sign-in and an empty scratch directory. Verify the effective auth mode, permitted tools and runtime boundary. Keep any observed shared account windows separate from the task ledger. |
| ChatGPT plan inference | Verify eligible registration, account, granted scope and documented streaming options. Approve roles individually. Block any required hard cap that the selected endpoint cannot enforce. |
| Claude personal task | Owner signs in through Claude Code. Use one isolated print-mode job, verify auth selection, disable implicit key/overage fallback, inspect terminal usage and revoke access. Confirm the intended frequency fits ordinary individual use before background scheduling. |
| Antigravity personal task | Delegate a discrete deliverable through the official runtime. Check terminal usage, permitted tools, cancellation and overage settings. Link the native quota view when the pinned interface lacks a documented machine-readable account balance. |
| Separately billed API | Require an explicit owner choice of credential, recipient, billing mode, currency, spending ceiling and fallback policy. A credit grant has its own eligibility and expiry. A subscription failure cannot activate this route. |

**Accounting contract.** A project step can create one logical job. Each dispatch attempt gets a unique durable ID. Charge one local launch per attempt and show underlying provider request counts only when reported. Apply all enabled budgets together, including world-wide and per-route limits. A launch counts for the configured duration of each rolling window. Retain the worst-case reserved usage after an uncertain result. Reconcile once per attempt. Never add a terminal total to its intermediate step totals. Keep currency and provenance with each cost field. Estimated API-equivalent cost and a settled charge have different fields.

**Admission example.** With a cap of three launches per rolling hour and two consumed, two simultaneous jobs contend for one slot. Exactly one acquires it. If that job loses contact after dispatch, keep its reservation. If consent is revoked before commit, discard its proposed creative output and retain its accounting record. Lowering the cap to one blocks further launches until the rolling total permits one.

**Qualification exit.** Test success, unsupported roles, expired login, unavailable quota, cancellation and cap denial. Mark each required control pass, fail or unknown. Enable a mode only when its required controls pass. Recheck on policy or adapter changes.

## 18 First implementation contracts

**Control contract.** Persist timestamps in UTC, durations in milliseconds and prices in integer millionths of the named currency. For a conditional write, the server returns an opaque ETag on read. An identical idempotent retry returns its saved response even when the original ETag is now stale. Reusing the same key with a different payload returns 409. For a new key, missing If-Match returns 428 where required, a stale one returns 412, and invalid content returns 422. Validate owner, scope and current access before replaying a saved response.

```json
{"schemaVersion":1,"profile":"Custom","routes":{"planning":"local.rules"},
 "limits":{"windowSec":3600,"maxCloudAttempts":0,
  "maxConcurrentCloud":0,"maxWorkerMsPerWindow":0,
  "attemptTimeoutMs":90000,"strict":true},
 "allowPaidFallback":false}
```

**Settings fixture.** Send the fields above in a settings PATCH with the revision from GET and a unique key. Each supplied map merges by key, arrays replace in full, omitted fields retain their values and unsupported fields or null values fail validation. Return the committed revision and ETag. A second viewer using the old revision must reload and reapply its intended change. In a fixture, a local mock adapter can finish an existing bounded job while a new route assignment applies to subsequent jobs.

**Replay contract.** A world snapshot returns a stream epoch, last durable sequence and state from the same read transaction. Subscribe with that epoch and sequence. Within the epoch the server replays the contiguous retained tail, then sends live events without a gap. The client ignores duplicates, requests replay on a gap and requests a fresh snapshot on cursor expiry, epoch change or backpressure. Pose ticks can drop freely. Closing the socket invalidates its presence lease on expiry and does not cancel world work.

**Worker commit contract.** A pending step is claimed with a monotonically increasing lease generation. Dispatch records the attempt and reservations before launch. Every result carries the job, attempt, generation, policy fence and expected target revision. A single write transaction checks all five, then commits action, revision and outbox event together. A late result can still settle known resource use exactly once. Old or revoked results have zero world effects. Never replay an external launch with uncertain outcome automatically.

**First runnable slice.** Given a clean offline profile with seed A, one empty notebook and one easel, run the same scheduler against an injectable clock with every viewer closed. Capture one self-chosen goal, at least one validated tool action, a saved editable revision and its exported digest. Kill and restart between save and delivery. Reopen two visible tabs, verify one arrival transition, one saved artifact and one unread note in the fixture where the creature chose to share. Run a second seed. Then repeat the first seed with one changed prior experience that favors the other tool. Verify the preference changes the chosen goal or tool parameters, stable identity, no provider calls and a resumption cursor after a visit. QA records seed, input events, logical steps and outputs. Real-time soak and character-art approval remain separate M2 checks.

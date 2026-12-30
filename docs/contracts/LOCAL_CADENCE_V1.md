# Local cadence, recovery and display projection v1.2

One Windows owner invokes `scripts/run_local_compute.py dispatch` every minute
from 13:50 to 16:50 Shanghai. The eight original observation slots remain;
13:55 is added for base preparation. A minute with no due job performs no
collection. `StartWhenAvailable` is best effort; Windows can delay a missed
start. Timeliness is measured from planned slot to actual accepted receipt,
not inferred from registration ([Microsoft documentation](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-startwhenavailable)).

`state/schedule.sqlite3` is local control evidence, separate from research and
account databases. An OS file lock owns execution; SQLite transactions only
claim or record work. The ledger retains failed and interrupted attempts,
TaskRun identities, actual planned/start/finish times, source/config/scope,
immutable package names and validated receipts. A durable UTC watermark blocks
clock rollback. A newer due slot supersedes older unstarted work; yesterday's
observations are never reconstructed as current successful slots.

Ledger v1.1 uses control schema 2 and retains the public manifest in a bounded
64KiB immutable record. It records EXPORTING intent before atomic file writing;
after a crash the exact manifest/body may be recovered, otherwise the attempt
is explicitly QUARANTINED. Unrelated outbox files are never adopted or deleted.
Supersession ends the old slot, attempt and pending upload job together.

Compute retry is bounded to two attempts with a 60-second cooldown. Exported
packages survive process/network failures. Initial POST plus two transport
retries send the identical package with fresh authentication nonces. Package
expiry, source/config/scope changes, current-session catch-up window (20
minutes), and fast-observation age (8 minutes) gate replay. Exhaustion records
FAILED_DELIVERY; it does not issue a new sequence just to resend content.
The current complete config-file bytes, provider, profile, explicit research
scope, canonical database identity and upload destination form a separate
execution hash. Before each replay the current config and provider admission
are checked again, including explicit withdrawal or expiry. This execution
identity does not replace the strategy config hash used by the receiver.

Managed packages bind `local-execution-lineage-v1` in the signed manifest:
actual full/fast mode, execution hash, config-file hash, base-input hash and
captured-quote-batch hash. The ledger's execution-context job must match that
manifest exactly. Private configuration/path contents are never included.

## Input and field dependency contract

| Output | Input and freshness |
| --- | --- |
| Quote / provisional OHLCV | Newly captured target batch, original provider timestamp/quality, existing 8-minute guard |
| Settled indicators / forecasts | Original settled-session inputs, source/config/version and exact raw/history/feature lineage; original as-of retained |
| Signal / decision board / structural snapshots | Recomputed from validated settled base plus captured current quotes; original all-enabled research background retained |
| Multi-period charts | Built locally for the same actual board/read-as-of; no server-side research calculation |
| Optional sector / market-context corroboration | Not refreshed in fast mode: explicitly unavailable, including nested overview/detail fields and digest |

Base fingerprints include canonical SQLite identity, provider, code/config,
34-target scope, all-enabled background, validated settled session, complete
history/revisions/quality, feature input lineage and successful scoped base
TaskRuns. No formula, prediction labels, thresholds or calibration changes.
The existing 15:15 cutoff invalidates the previous base; it is not independent
proof that today's provider data is settled. Required failures remain failures.
The existing typed non-realtime closed-session exception stays limited to its
previously approved windows and never promotes raw collector quality.

Projection v1.2 suppresses skipped optional evidence at its exact consumer
paths before computing content hashes. Grades are retained because the existing
classification uses quotes/technical indicators, not the appended sector
corroboration. Forecast as-of, board snapshot and input identities are retained.
UNKNOWN / actionable=false / not_calibrated remain mandatory.

## Rollout and acceptance

Preview `migrate_local_cadence_task.ps1` with exact old/new source identities.
Apply requires a fresh verified canonical SQLite backup and creates an
immutable UTF-16 task XML backup. It updates the existing owned action and
triggers, preserves its principal and unrelated settings, and restores its
definition if validation fails. Do not run the legacy and minute controllers
in parallel. Do not restart/log out the computer or change credentials.

For a controller already using dispatch, require explicit `-PreserveCadence`.
The old eight-trigger conversion is a separate path. Require one root task,
one action, Ready, IgnoreNew, start-when-available, priority 7 and a 20-minute
limit. Verify the Shanghai offset, the weekday 11:38 window (20 minutes)
and the daily 13:50 window (270 minutes), both repeating every minute.
Reject duplicate paths, drift, missing review evidence and unregistered
target or rollback identities. Run each pinned source's strategy digest in
its own interpreter. Keep all backup and recovery material on the owner's
local machine. Confirm the plan and the task again after the immutable local
backup. Update the action only and verify the action, principal, triggers and
settings. Never overwrite an intervening edit to attempt recovery. See the
[producer runbook](../BUNDLE_IDENTITY_AND_WEEKEND_RUNBOOK.md) for approval,
local Docker recovery and deployment gates.

`observe_local_cadence.py before` from 13:50 to 13:55 captures a read-only
baseline. `after` from 17:50 to 18:30 compares all 14 research tables' exact
counts, INSERT, UPDATE, DELETE and bytes, database/statistics identity and
runtime roles. The 17:50 opening follows the 17:40 slot's 600-second deadline.
The earlier 16:35 after-capture remains historical evidence for its original
short-window scope and cannot pass the revised full-day observer. Missing
metrics, a reset/restart or an incomplete window is not zero-growth PASS.
PostgreSQL's explicit null stats_reset is retained as an identity value, while
a missing field or changed reset identity is UNKNOWN.

Two distinct verified trading days with the same release identities are needed.
The summary validates each daily report's capture and generation times and all
12 receipt-backed slots. Its operational PASS leaves `consumer_identity` as
`NOT_RUN`; authenticated website same-generation consumption needs its own
actual per-day evidence. A process exit code alone is not slot acceptance.

For a versioned website Compose deployment, pass the producer commit as
`--expected-source-sha`, the website image OCI revision as
`--expected-runtime-source-sha`, and the exact Compose project as
`--runtime-project etf-v1-0-N-XXXXXXXX`, where the suffix is the first eight
characters of the website revision. The observer uses only the corresponding
api/worker/scheduler names and validates their immutable image ID, OCI source
label, producer SHA, config hash and local-bundle read-only settings. Omitting
the new options preserves legacy single-identity observation semantics. Do not
mix daily reports with different producer, runtime or project identities.

This code does not register or rebind Windows tasks. Previously recorded
before/after observer tasks were disabled; current registration and exact action
must be checked independently before a natural run. The old remote 14-table SQL
helper and both `ssh` and `scp` executables must be available and independently
verified for the target host. Earlier local OpenSSH rejected its config ACL,
while a separately pinned Git for Windows SSH command connected. This source
still calls `ssh` and `scp` from PATH and does not change machine ACLs or claim
that the old helper is available. Local stored-report summary remains usable
without accessing that helper; website, natural triggers and two real sessions
remain separate acceptance items.

Fast delivery target is 120 seconds, full preparation/settlement 600 seconds.
Provider failure or an unmet target is recorded; no market gate is relaxed.
Stability verifier v2 checks the entire required stage set, unique TaskRun IDs,
actual mode (including full fallback), successful upload and exact manifest /
receipt / execution lineage. Twelve distinct, increasing generations are needed;
one quote-only job or one receipt copied across slots cannot pass. Older weak
v1 reports cannot qualify the new release.
Natural Windows event-history evidence, authenticated browser consumption,
phone acceptance and investment-strategy qualification remain separate from
accepted delivery and the two endpoint runtime captures.

### Windows task metadata

The observer reads the fixed root task through the local Task Scheduler.
Use the native last and next run times, including seconds and the system
UTC offset. Some Windows systems return the minute in the seconds field
through the CIM query. Keep the result code unsigned. If the task has
never run or either time is missing, the observation is unavailable.
Only the expected source revision from a single action may be exported.
Never store the action arguments or use a scheduled time to infer a
natural trigger, the first accepted receipt, or on-time delivery.

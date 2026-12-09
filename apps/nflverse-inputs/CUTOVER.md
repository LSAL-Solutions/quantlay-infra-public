# Input handoff and legacy retirement

The prepared final cluster roots and Dagster workspace replace `quantmodel-lab`
and `quantmodel-prod` with `nflverse-inputs-lab` and `nflverse-inputs-prod`, and
remove the two live Deployments and two sealer CronJobs. This file describes the
execution order; preparation and render validation do not activate anything.

The current first-stage roots are **additive**: they retain the old resources
and original Dagster workspace, adding only the two stopped input bridges.
The final workspace text is preserved at
`qualification/input-handoff-v1/stage-one-preserved-final/40-dagster.yaml`
under the TensorLens artifact root, SHA256
`d565199c42332123269586623bc5c7f70b3109494a5d38677f62fc66569d8660`.
It is not part of the first-stage deployment. Do not register both owners or
apply the final removals until the checks below have passed.

## Retain acquisition ownership before applying final roots

1. Capture the old schedule/sensor identities, cursors, running state, queued and
   active runs, image pins, run contexts, and all four producer claims. The
   read-only inventory at `2026-10-11T06:16:08Z` found ingestion **RUNNING** in both
   environments, forecast triggers **STOPPED**, and both `week_cutover_when_due`
   sensors **RUNNING**. It found zero active/queued Dagster runs. Repeat this
   inventory immediately before execution; do not use an old empty-run snapshot
   as proof that no job is now active.
2. First apply only the two new input overlays beside the old Deployments, before
   applying the final roots or workspace replacement. Wait for both new gRPC
   services on Spark1/2; inspect their definitions directly. They must expose
   only `nflverse_ingest`, the ten releases, `nflverse_snapshot`, its snapshot
   check, one STOPPED ingest schedule and zero sensors. Check that resolved runs
   use the saved environment image, matching definitions ConfigMap and original
   producer claim. Do not register both origins simultaneously: they own the
   same asset keys.
3. Stop all RUNNING automation in the two old origins: the ingestion schedule
   and week-cutover sensor are currently the two per environment. Verify the
   old forecast schedule and pre-kickoff sensor remain STOPPED. Keep their
   historical records and cursors. Let an already-running acquisition finish;
   do not start the new owner while an old acquisition is queued or running.
   If a legacy forecast/cutover run appears, resolve its active state explicitly
   before deleting its code location; this handoff does not cancel it silently.
4. Apply the prepared workspace replacement, retaining `tensorlens-ml`. Once
   Dagster loads the new origins successfully, start **only** each matching
   `nflverse_ingest_on_update_times` schedule whose saved old state was RUNNING.
   A previously STOPPED acquisition stays STOPPED. Neither forecast triggers
   nor week-cutover sensors are copied. Verify one active acquisition owner per
   environment and preserve all five UTC expressions: `20 0,6,12,18 * * *`,
   `20 7 * * *`, `20 4 * * *`, `0 21 * * 0`, `20 10 * * *`.
5. Record the first successful new acquisition, its original claim/mounts,
   snapshot path/hash and asset check. The immutable definitions file remains
   mounted in the run pod so Dagster can reconstruct its saved Python origin.
   A missed handoff window can be covered by one explicit ingestion run after
   confirming no duplicate acquisition; it must not invoke training.

If readiness or ingestion fails, restore the previous workspace and resume only
those old ingestion schedules that were previously running. Keep old forecast
and cutover triggers stopped. Preserve the new failure evidence and do not
remove any producer claim.

## Verify the completed-output path before retiring workers

The existing sealer also transports bronze book catalogs and triggers narrative research. Database replacement must cover those side effects before removing it:

- Publish each successfully uploaded catalog after the existing `ci/sources/run.sh` bronze copies complete, keyed idempotently by environment/game/catalog SHA and carrying original revision/as-of information. A failed game refresh must not suppress another game's completed catalog. Persist retries on existing odds state; do not spend another acquisition credit solely to retry a database write. No new timer is required.
- Publish numeric TensorLens outcomes on prediction or pipeline completion into the agreed forecast schema. Preserve every target, horizon, entity, availability reason and model/input identity. Existing narrative article tables are not the numeric forecast schema.
- Preserve needed schedule, roster, team/reference data and existing already-started game material while the Flutter readers move to the reports datastore.
- Keep narrative research event compatibility or explicitly version both ends. Current `QuantlayResearchReadyV1` requires a content-addressed input below `current_week/`, a verified SHA, a cutoff, and durable `ready.<event-id>` outbox entries before delivery. A PostgREST query URL is not a compatible substitute for that immutable input path.

The numeric/books schema, restricted writer roles, secret projections and narrow database network paths have separate source and database qualification receipts; deployment must verify those exact versions. Do not grant a writer role to Flutter or place those credentials into training/code-location pods.

## Exact final retirement diff

The changes below are prepared in the final roots. Apply them only after the input handoff and completed-output path are verified:

| File | Later change |
| --- | --- |
| `clusters/lab/kustomization.yaml` | Remove references to `../../apps/quantlay-sealer/overlays/lab`, `../../apps/quantmodel/overlays/lab`, and `../../apps/quantlay-live/overlays/lab`. Keep the new input location, TensorLens and TensorStore. |
| `clusters/prod/kustomization.yaml` | Remove matching production sealer, quantmodel and quantlay-live references. Keep new production input location and all independent site/data/report resources. |
| `platform/ml/40-dagster.yaml` | Apply the preserved two-entry workspace replacement only at handoff; keep TensorLens and all shared launcher/queue/database configuration. |
| Existing Dagster state | Confirm old forecast schedules/sensors and `week_cutover_when_due` stay stopped, then retain their historical runs/materializations/cursors for audit. |

The intended removal set is only two `quantlay-sealer` CronJobs, two old
`quantmodel-*` Deployments and Services, two `quantlay-live-*` Deployments and
their exact generated live configuration. Suspend the old sealer CronJobs
before retirement and let their active Jobs finish. One sealer Job in each
environment was active at the recorded snapshot; query again immediately before
retirement. No replacement `*/2` schedule is created.

**LAB has Flux `prune: true`; PROD has `prune: false`.** Removing production root
references alone leaves the old production objects running. After the desired
state is reconciled, remove only the exact retired production objects, using the
captured UIDs/names and checking for active jobs first. Do not switch broad
production pruning on as a shortcut. The final render comparison records the
per-environment resource set; retained data and independent workloads are not
part of that set. Stop/delete no unrelated job.

## Preserve durable inputs and shared infrastructure

Keep `platform/ml/45-producer-work.yaml` and all four producer claims (`producer-work-s2`, `producer-work-prod-s2`, `producer-work`, `producer-work-prod`). Their backing volumes have **Delete** reclaim policies. They retain raw snapshot/manifests, niche/family/axis tensors, old model receipts, pipeline state, profiles, TensorStore and live/site history. Retiring a worker does not authorize deleting these datasets.

Keep `datalake/odds-poller` and its `*/10` UTC acquisition schedule/state, `ml/tensorstore-lab` and its `*/30` migrator, all source archives including separately imported NGS/PFF, existing reports PostgreSQL/REST/Realtime and backups, Dagster PostgreSQL/control plane/backups, NATS streams/buckets/credentials, Garage bronze/gold archives, `quantlay-data`, the report agent and needed static data. The actual reused NFLverse ingest lists ten files but no NGS/PFF source, despite a Next Gen comment in its cron list.

TensorLens source and artifact NFS mounts are distinct from the old producer local PVCs. Keeping acquisitions does not automatically import them into a frozen model release. The currently qualified TensorLens provider is pregame-only; retiring the legacy ESPN/live engine loop does not create live-update support.

The durable audit is under `/home/leoc619/quantmodel-data/tensorlens-ml/qualification/legacy-sealer-audit-20261011`. Initial bridge render evidence is under `qualification/input-only-locations-20261011`; the current runtime inventory, final root/workspace diff and schedule handoff plan are under `qualification/input-handoff-v1`. Preserve both when task worktrees are eventually cleaned up.

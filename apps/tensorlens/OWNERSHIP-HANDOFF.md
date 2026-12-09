# Move the existing engine from LAB to PROD ownership

This changes the owner of exactly `ml/Deployment/tensorlens-engine-ml` and
`ml/Service/tensorlens-engine-ml`. It retains their names and Deployment selector,
the one-replica `Recreate` policy, Spark1/Spark2 affinity, and existing artifact
and state PVC references. LAB keeps Dagster, the shared PVs/PVCs and existing
shared transport policy. Production creates only its release ConfigMap and
scoped publication policy in addition to adopting the engine. LAB temporarily
retains the old release ConfigMap with identical bytes/hash, preventing an
early LAB reconciliation from pruning the still-running old pod's configuration.
It contains only the original LAB settings and is unused by the new engine.

Do not merge the final resource move while the old LAB owner can prune these
objects without protection. Flux documents the required protect → move → verify
sequence in its [resource-move FAQ](https://fluxcd.io/flux/faq/#how-can-i-safely-move-resources-from-one-dir-to-another).

1. Capture both object UIDs, the immutable Deployment selector and the existing
   artifact/state PVC UIDs. Apply and reconcile a predecessor PR adding only
   this annotation to both existing LAB-owned engine objects:

   ```yaml
   metadata:
     annotations:
       kustomize.toolkit.fluxcd.io/prune: disabled
   ```

   The exact patch against `ebb5846` is retained in the activation evidence as
   `01-protect-existing-engine.patch`. Verify the annotation on **both live
   objects** before merging the move. If an operator applies the same narrow
   protection directly during a controlled handoff, stop the old owner from
   reconciling the previous source until the annotation and new source are
   verified; a patch file alone is not evidence of protection.

2. Merge the reviewed separation PR. Reconcile `quantlay-prod` to that exact
   revision. The PROD overlay adopts the existing Deployment/Service; it retains
   prune protection. Its generated ConfigMap supplies the exact Week5 bundle,
   release path and worker, and only its engine receives PROD NATS/database
   credentials. The downward API supplies the actual compute node name.

3. Verify the old Deployment and Service UIDs are unchanged, their Flux owner
   labels now name `quantlay-prod`, the stage container verifies the expected
   release, the one engine pod is Ready on Spark1 or Spark2, and `/v1/release`
   returns the selected lifecycle/runtime identities. A `Recreate` rollout has
   a bounded serving gap while the existing journal volume moves; do not start
   a second writer to hide it. Do not admit production games until the owner,
   scoped broker resources and database selection are independently verified.

4. Reconcile `quantlay-lab` to the same revision. Verify its inventory no longer
   contains the two engine objects and does still contain the code location and
   all existing storage. Confirm code and engine images match, LAB generated
   jobs retain LAB credentials, and all retained PVC UIDs are unchanged. Prune
   protection makes the owner-order race safe; do not rely on reconciliation
   timing alone.

5. Only after both inventories and UIDs are recorded may a follow-up PR remove
   the two temporary prune annotations and the retained old LAB release
   ConfigMap generator. This proposed patch intentionally keeps them. Any rollback must protect and transfer ownership back with the same
   procedure and restore the complete prior image/bundle/worker tuple. Keep the
   journal and original data; never delete a PVC or strip finalizers.

No legacy `quantlay-live` source overlay is changed here. Its acquisition handoff
follows the separate pregame publication and live-stream qualification gates.

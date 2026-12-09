#!/bin/sh
# Copy a volume's data from its local-path claim into a new claim on Longhorn. The owner runs it in a window,
# with the workload stopped (README.md, "Moving a workload"). It does not delete or change the old claim.
#
#   platform/longhorn/migrate-pvc.sh NAMESPACE OLD_CLAIM NEW_CLAIM [--uid UID]
#
# The new claim gets the old one's size and access mode, on the `longhorn` StorageClass. A Job mounts both
# (it lands on the old volume's node, where local-path pins it) and copies with tar, keeping modes and times.
# As root (the default) it keeps ownership too. In a namespace that enforces the restricted pod security level
# (agent-harness, personal) root is refused: pass --uid with the files' owner (999 for the Postgres images),
# and the copy runs as that user, with the new volume's group set to it.
set -eu

[ $# -ge 3 ] || { sed -n '2,12p' "$0"; exit 2; }
ns=$1 old=$2 new=$3; shift 3
uid=0
while [ $# -gt 0 ]; do
  case $1 in
    --uid) uid=$2; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
kubectl=${KUBECTL:-kubectl}
busybox=docker.io/library/busybox@sha256:d82c2ab94640ded77cf76514ce6a84870761105058a4a9e51b05a8a79be97a6c  # 1.37.0 arm64, as the janitor

size=$($kubectl -n "$ns" get pvc "$old" -o jsonpath='{.spec.resources.requests.storage}')
mode=$($kubectl -n "$ns" get pvc "$old" -o jsonpath='{.spec.accessModes[0]}')
users=$($kubectl -n "$ns" get pods -o jsonpath="{range .items[*]}{.metadata.name}{' '}{range .spec.volumes[*]}{.persistentVolumeClaim.claimName}{' '}{end}{'\n'}{end}" \
        | awk -v c="$old" '{for (i = 2; i <= NF; i++) if ($i == c) print $1}')
if [ -n "$users" ]; then
  echo "$old is still mounted by: $users. Stop the workload first (README.md)." >&2
  exit 1
fi

$kubectl apply -f - <<YAML
apiVersion: v1
kind: PersistentVolumeClaim
metadata: { name: $new, namespace: $ns, labels: { quantlay.world/migrated-from: $old } }
spec:
  accessModes: [$mode]
  storageClassName: longhorn
  resources: { requests: { storage: $size } }
YAML

if [ "$uid" -eq 0 ]; then
  security="securityContext: { runAsUser: 0 }"
  pod_security=""
else
  security="securityContext: { runAsUser: $uid, runAsGroup: $uid, runAsNonRoot: true, allowPrivilegeEscalation: false, capabilities: { drop: [ALL] }, seccompProfile: { type: RuntimeDefault } }"
  pod_security="securityContext: { fsGroup: $uid }"
fi
job=migrate-$(printf '%s' "$new" | cut -c1-40)
$kubectl -n "$ns" delete job "$job" --ignore-not-found
$kubectl apply -f - <<YAML
apiVersion: batch/v1
kind: Job
metadata: { name: $job, namespace: $ns, labels: { app.kubernetes.io/name: longhorn-migrate } }
spec:
  backoffLimit: 0
  ttlSecondsAfterFinished: 86400
  template:
    spec:
      restartPolicy: Never
      automountServiceAccountToken: false
      $pod_security
      containers:
        - name: copy
          image: $busybox
          $security
          command:
            - sh
            - -c
            - cd /from && tar cf - . | (cd /to && tar xpf -) && echo copied && du -s /from /to
          volumeMounts:
            - { name: from, mountPath: /from, readOnly: true }
            - { name: to, mountPath: /to }
      volumes:
        - { name: from, persistentVolumeClaim: { claimName: $old, readOnly: true } }
        - { name: to, persistentVolumeClaim: { claimName: $new } }
YAML

$kubectl -n "$ns" wait --for=condition=complete "job/$job" --timeout=2h \
  || { $kubectl -n "$ns" logs "job/$job"; echo "copy failed; $old is untouched" >&2; exit 1; }
$kubectl -n "$ns" logs "job/$job"
echo "$old -> $new ($size, $mode) copied. Now merge the workload's switch to $new (README.md)."

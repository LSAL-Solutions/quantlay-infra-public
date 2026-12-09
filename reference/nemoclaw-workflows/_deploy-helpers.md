# CI/CD pattern (locked 2026-04-27)

After today's `/etc/rancher/k3s/registries.yaml` rollout to all 3 spark
nodes, the deploy pattern for ANY service is:

```bash
TAG="${GITHUB_SHA::7}"
IMAGE="registry.local:5000/nemoclaw/<service>:${TAG}"

# 1. Build (runs on the runner pod, which has docker.sock mounted from spark3)
docker build -t "$IMAGE" -f path/to/Dockerfile .

# 2. Push to in-cluster registry NodePort
#    (every node serves localhost:30500, kube-proxy hairpins to the registry pod)
docker tag "$IMAGE" "localhost:30500/nemoclaw/<service>:${TAG}"
docker push "localhost:30500/nemoclaw/<service>:${TAG}"

# 3. Update Deployment — k3s containerd on whatever node the pod lands on
#    pulls via registry.local:5000 (mirrored to localhost:30500 by registries.yaml)
kubectl -n apps set image deploy/<service> <container>="$IMAGE"
kubectl -n apps rollout status deploy/<service> --timeout=300s
```

**No scp. No k3s ctr import. No host SSH dance.** The runner builds,
pushes once, and every node pulls on demand.

## Per-service workflow files in this directory

- `deploy-payment-api.yml`
- `deploy-chat-backend.yml`
- `deploy-checkout-api.yml`
- `deploy-manage-ui.yml`

Each uses the `nemoclaw` ARC scale set (per `infra/cicd/values-nemoclaw.yaml`)
and is path-filtered so a change to e.g. `apps/chat-backend/` only triggers
the chat-backend workflow.

## Adding a new service

1. Make a new `.github/workflows/deploy-<service>.yml` from one of the
   existing templates.
2. Update the `paths:` filter to match the service's source dir.
3. Update `IMAGE_NAME`, `DEPLOY_NAME`, `CONTAINER_NAME`, `DOCKERFILE`,
   and `BUILD_CONTEXT` env vars.
4. Push to main. First run will create the image; subsequent runs deploy
   on every push touching that path.

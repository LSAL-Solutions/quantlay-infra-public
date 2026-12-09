# work-api: the Work board's API for the console

The estate console's Work board lives in the harness's Postgres, in the `work` schema (agent-harness
`docs/BOARD.md`). Agents change it directly. The console reaches it through `work-api`, NpgsqlRest 3.21.0
(`30-work-api.yaml`):

| Console path | Endpoint |
|---|---|
| `GET /api/work` | the board (`QuantlayWorkV1`), as the console reads it today |
| `POST /api/work/intents` | one change, the intent as the body, as the console sends it today |
| `GET /api/work/changes?since=<version>&wait=25` | answers as soon as anyone, agent or person, changes the board |

Who makes a change: owner's decision, 2026-10-07.
- `work-api` is reachable only from the console's pod (`work-api-from-the-console`).
- The console's nginx fills `X-Work-Actor` from Cloudflare Access's `Cf-Access-Authenticated-User-Email`. It
  overwrites anything the client sent (`platform/quantlay-ops/30-console.yaml`).
- Without it, a change is refused (403).

NpgsqlRest connects as `work_api`. That login may run the three endpoint functions and nothing else: it can't
read the tables or reach the other functions. The init container, from the harness image, applies the schema,
sets the login's password, and the first time copies in the ops service's board. It does that only into a board
never written, so it runs safely on every start.

## Before the first start (owner, in order)

1. **Mirror the image.** One linux/arm64 image:
   ```sh
   crane copy docker.io/vbilopav/npgsqlrest:v3.21.0-arm registry.local:5000/npgsqlrest:v3.21.0-arm
   crane digest registry.local:5000/npgsqlrest:v3.21.0-arm
   # sha256:9b8e69f621247c67a778b283da1a03f93c5d545c66374415736d79dd55855fde, as kustomization.yaml pins
   ```
   A different digest (another copy tool) goes in `kustomization.yaml` in its place.
2. **Make the login's password.**
   ```sh
   kubectl -n agent-harness create secret generic work-api-credentials --from-literal=password="$(openssl rand -hex 24)"
   ```
3. **Merge agent-harness PR #35** (the board) and let its CI promote the platform image here. The init
   container runs `python -m agent_harness.backend.board`, which earlier images don't have.
4. **Merge this.** Flux starts `work-api`, then rolls the console with its new routes.

## Check

```sh
kubectl -n agent-harness logs deploy/work-api -c board-schema   # "imported from ...: version 1" the first time
kubectl -n agent-harness get pods -l app.kubernetes.io/name=work-api   # Running, 1/1
```

Then open the console's Work page. The SAMPLE chip is gone, and the board is the one the ops service kept. A
change there shows in `GET /api/work/changes?since=<version>` with your email as the actor.

## Not here yet

- The console reading `/api/work/changes` to follow agents' changes live (estate-dashboard), and showing a
  refusal's `title`.
- The ops service's own `/work` routes go when the ops service does: the harness's Agent Protocol server
  replaces it.

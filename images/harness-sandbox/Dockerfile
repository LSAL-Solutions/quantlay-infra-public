# The harness's sandbox: Python, plus kubernetes-sigs/agent-sandbox's sandboxd (v1.0.5) as the entrypoint. The
# harness reaches sandboxd by pod IP: REST for files on 8080, gRPC for processes on 9090
# (platform/agent-harness/05-agent-sandbox.yaml). Commands run in this image, so its tools are what a worker has.
#
# sandboxd has no released image (agent-sandbox promotes only the controller, the router and two example runtimes,
# and its staging builds are garbage-collected), so it is built here from the tagged module. `go install ...@v1.0.5`
# fetches through proxy.golang.org and checks the module against sum.golang.org; v1.0.5 is commit 82d410efd5a2.
#
# CI builds it (.github/workflows/images.yml) on any pull request that changes it, pushing
# registry.local:5000/harness-sandbox:<commit>; pin the digest from the job summary in 05-agent-sandbox.yaml.
FROM docker.io/library/golang:1.27.1 AS sandboxd
ARG AGENT_SANDBOX=v1.0.5
ARG AGENT_SANDBOX_SHA=82d410efd5a279e887cdcf8c01e742a345fef63d
ENV CGO_ENABLED=0 GOFLAGS=-trimpath
RUN go install -ldflags="-s -w \
      -X sigs.k8s.io/agent-sandbox/internal/version.gitVersion=${AGENT_SANDBOX} \
      -X sigs.k8s.io/agent-sandbox/internal/version.gitSHA=${AGENT_SANDBOX_SHA}" \
      "sigs.k8s.io/agent-sandbox/packages/sandboxd/cmd/sandboxd@${AGENT_SANDBOX}"

# The same Python the harness's per-command sandbox ran (its HARNESS_AGENT_SANDBOX_PROFILE image, removed 2026-10-07).
FROM docker.io/library/python@sha256:349275ed26e7aea20752e1fd63c40c30a0281d324e51fb41612c2433cb6482d4
COPY --from=sandboxd /go/bin/sandboxd /usr/local/bin/sandboxd
RUN mkdir -p /workspace && chown 1000:1000 /workspace && /usr/local/bin/sandboxd --version
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
WORKDIR /workspace
EXPOSE 8080 9090
ENTRYPOINT ["/usr/local/bin/sandboxd", "--root-dir=/workspace", "--rest-port=8080", "--grpc-port=9090"]

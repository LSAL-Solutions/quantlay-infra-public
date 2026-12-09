# GitHub's MCP server (github-mcp-server) for the agent harness, behind supergateway
# (platform/agent-harness/43-mcp-github.yaml).
#
# The server authenticates as a GitHub App installation only in its stdio mode (its docs/github-app-auth.md: "not
# available for the `http` command"), so it runs as stdio behind supergateway, which serves it as streamable HTTP
# with one server process per MCP session. The binary is copied from GitHub's own image (ghcr.io, a multi-arch index
# with linux/arm64; a static Go binary). supergateway is the npm package at an exact version (npm checks its
# integrity hash), on a current Node: its own image (docker.io/supercorp/supergateway) is Node 20, past its end of
# life. ca-certificates for the binary's TLS to api.github.com; tini reaps the per-session processes.
#
# CI builds it (.github/workflows/images.yml) on any pull request that changes it, pushing
# registry.local:5000/github-mcp:<commit>; pin the digest from the job summary in
# platform/agent-harness/kustomization.yaml.
FROM ghcr.io/github/github-mcp-server:v1.14.0@sha256:7aaeeec9ae4fe9a736d100c1ff0798f3c219b5009e05f5d3945fcacb13cc196b AS github

FROM docker.io/library/node:24.21.0-trixie-slim@sha256:173f125896c3b47ddf056734c7ea789d04595a6a08769a8f78e0df642781fb66
ARG SUPERGATEWAY=4.1.0
ENV NODE_ENV=production
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates tini \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g --omit=dev --no-audit --no-fund "supergateway@${SUPERGATEWAY}" \
 && npm cache clean --force \
 && test "$(node -p 'require("/usr/local/lib/node_modules/supergateway/package.json").version')" = "${SUPERGATEWAY}"
COPY --from=github /server/github-mcp-server /usr/local/bin/github-mcp-server
RUN /usr/local/bin/github-mcp-server --help >/dev/null
USER node
WORKDIR /home/node
EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "supergateway"]

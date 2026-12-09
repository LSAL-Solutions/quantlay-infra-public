# Chrome DevTools MCP (chrome-devtools-mcp) for the agent harness, behind supergateway
# (platform/agent-harness/20-mcp-browsers.yaml).
#
# chrome-devtools-mcp speaks MCP over stdio only, so supergateway serves it as streamable HTTP, one server process
# (and one headless browser) per MCP session. Neither project publishes a usable arm64 image of this pair:
# chrome-devtools-mcp has no image, and supergateway's own (docker.io/supercorp/supergateway) is Node 20, past its
# end of life. Both are npm packages, installed here at exact versions; npm checks each against the registry's
# integrity hash.
#
# The browser: chrome-devtools-mcp supports Chrome and Chrome for Testing, and neither ships linux-arm64 builds, so
# it runs Debian's Chromium (Debian 13 builds it for arm64 and keeps it current through trixie-security), through
# --executablePath=/usr/bin/chromium. The build fails if Chromium doesn't run here.
#
# CI builds it (.github/workflows/images.yml) on any pull request that changes it, pushing
# registry.local:5000/chrome-devtools-mcp:<commit>; pin the digest from the job summary in
# platform/agent-harness/kustomization.yaml.
FROM docker.io/library/node:24.21.0-trixie-slim@sha256:173f125896c3b47ddf056734c7ea789d04595a6a08769a8f78e0df642781fb66
ARG CHROME_DEVTOOLS_MCP=1.10.1
ARG SUPERGATEWAY=4.1.0
ENV NODE_ENV=production
RUN apt-get update \
 && apt-get install -y --no-install-recommends chromium fonts-liberation fonts-noto-color-emoji ca-certificates tini \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g --omit=dev --no-audit --no-fund "chrome-devtools-mcp@${CHROME_DEVTOOLS_MCP}" "supergateway@${SUPERGATEWAY}" \
 && npm cache clean --force \
 && /usr/bin/chromium --version \
 && test "$(node -p 'require("/usr/local/lib/node_modules/chrome-devtools-mcp/package.json").version')" = "${CHROME_DEVTOOLS_MCP}" \
 && test "$(node -p 'require("/usr/local/lib/node_modules/supergateway/package.json").version')" = "${SUPERGATEWAY}"
USER node
WORKDIR /home/node
EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "supergateway"]

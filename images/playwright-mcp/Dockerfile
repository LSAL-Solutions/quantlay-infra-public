# Playwright MCP (@playwright/mcp) for the agent harness: headless Chromium behind streamable HTTP
# (platform/agent-harness/20-mcp-browsers.yaml).
#
# Microsoft publishes mcr.microsoft.com/playwright/mcp with a linux/arm64 variant, but its newest tag is v0.0.82
# (checked 2026-10-07), while 0.0.83 has been the latest release on npm since 2026-09-28; the owner's rule is the
# latest release. So it is built here the way upstream's Dockerfile at v0.0.83 builds it: node:lts-slim (Node 24 on
# Debian 12), Playwright's own Chromium build (Playwright publishes linux-arm64 Chromium; Chrome for Testing has no
# linux-arm64 builds), the system packages Playwright says it needs, and tini as PID 1 to reap browser processes.
# npm checks every package against the registry's integrity hash; @playwright/mcp 0.0.83 pins playwright and
# playwright-core 1.64.0-alpha-1790635538000 exactly.
#
# CI builds it (.github/workflows/images.yml) on any pull request that changes it, pushing
# registry.local:5000/playwright-mcp:<commit>; pin the digest from the job summary in
# platform/agent-harness/kustomization.yaml.
FROM docker.io/library/node:24.21.0-bookworm-slim@sha256:d6aa754f16b3197301076f047b5def2f02ea1dbbc2ca920407d46d7ec7f87b20
ARG PLAYWRIGHT_MCP=0.0.83
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright NODE_ENV=production
WORKDIR /app
RUN npm install --omit=dev --no-audit --no-fund "@playwright/mcp@${PLAYWRIGHT_MCP}" \
 && npm cache clean --force \
 && ./node_modules/.bin/playwright-core install-deps chromium \
 && apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/* \
 && ./node_modules/.bin/playwright-core install --no-shell chromium \
 && chmod -R a+rX /ms-playwright \
 && test "$(node -p 'require("@playwright/mcp/package.json").version')" = "${PLAYWRIGHT_MCP}"
USER node
WORKDIR /home/node
EXPOSE 8931
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "node", "/app/node_modules/@playwright/mcp/cli.js", "--headless", "--browser", "chromium", "--no-sandbox"]

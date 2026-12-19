#!/usr/bin/env bash
# Optional: run Claude Code through Caveman's local proxy with trim-2 (keeps only the tool-result lines your ask needs).
# Pinned CLI 5.1.0 (Apache-2.0, https://github.com/JuliusBrussee/caveman). Ephemeral: changes no Claude config.
# Works with API keys and Pro/Max subscription logins (auth passes through). Needs Node >= 22.13 and `claude` on PATH.
# Terminal only: the desktop app cannot be wrapped. `--off` = metering only, nothing rewritten (use it for A/B).
set -euo pipefail
node -e 'const [a,b]=process.versions.node.split(".").map(Number); if(a<22||(a===22&&b<13)){console.error("Node >= 22.13 required, found "+process.version);process.exit(1)}'
command -v claude >/dev/null || { echo "claude not found on PATH" >&2; exit 1; }
exec npx -y @caveman-ai/cli@5.1.0 wrap "$@" claude

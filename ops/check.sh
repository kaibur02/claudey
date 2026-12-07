#!/bin/sh
# Everything CI would run: generated contracts, type-check, viewer build and all tests.
set -eu
cd "$(dirname -- "$0")/.."
uv sync --frozen --quiet
uv run python ops/gen_contracts.py
git diff --exit-code -- packages/contracts
(cd apps/viewer && npm ci --no-audit --no-fund >/dev/null && npm run build >/dev/null)
uv run pytest
# The browser tests again in Firefox (Playwright's build).
CLAUDEY_BROWSER=firefox uv run pytest tests/test_viewer_e2e.py

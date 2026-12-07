# Task runner for agenticenv-agent. Run `just --list` for the full list.
#
# The RAG / MCP side lives in AgenticEnv. Recipes that need its checkout (the
# sandbox image, the database schema) find it at $AGENTICENV_ROOT, ~/AgenticEnv
# by default.

set dotenv-load := true

agenticenv_root := env_var_or_default("AGENTICENV_ROOT", env_var("HOME") / "AgenticEnv")

# Install the uv workspace (all packages + dev tooling).
setup:
    uv sync --all-packages

# ruff (lint + format check), mypy --strict, import-linter.
lint:
    uv run ruff check packages
    uv run ruff format --check packages
    uv run mypy -p openhands_adapter
    uv run mypy -p openhands_bridge
    uv run lint-imports

# Unit + contract tests only (no PostgreSQL required).
test:
    uv run pytest packages -m "not integration and not e2e" -q

# Full test suite, including integration tests (PostgreSQL from AgenticEnv's
# `just db-up`). Runs on a throwaway agenticenv_test database, rebuilt each time
# (see conftest.py), with AgenticEnv's migrations.
test-integration:
    AGX_MIGRATIONS_DIR={{agenticenv_root}}/migrations uv run pytest packages -m "not e2e" -q

# End-to-end OpenHands sandbox smoke test (Docker + llama-server required, not run in CI).
test-e2e:
    uv run pytest packages/openhands_adapter -m e2e -q

# Render OpenHands LLM + MCP config from configs/models.yaml + configs/mcp/*.yaml.
render-openhands-config:
    bash infra/scripts/render-openhands-config.sh

# Render infra/systemd/llama-bridge.{socket,service} for the Docker sandbox
# (WP08b) to reach llama-server, which stays bound to 127.0.0.1 only (needs
# sudo to install; the script prints the exact commands).
render-llama-bridge:
    bash infra/scripts/render-llama-bridge.sh

# Start the WebSocket bridge (127.0.0.1:8300 by default) for a chat client, e.g. agenticenv-chat.
run-bridge:
    uv run openhands-bridge

# Sandbox image with the C++ tools and AgenticEnv's code MCP servers (WP17 §6).
# The build context is the AgenticEnv checkout: the image installs its packages.
# Host network: a build on the default bridge would add and tear down a veth on
# docker0 (AgenticEnv issue #8).
build-agent-image:
    docker build --network host -f infra/docker/agent/Dockerfile -t agenticenv/agent:latest {{agenticenv_root}}

# Measure the agent on real tasks (WP17 §1). Docker + llama-server, minutes per task.
bench-agent label *args:
    uv run bench-agent --label {{label}} {{args}}

# Stop every leftover agent-server-* sandbox container (one at a time). The bridge
# also does this on startup / around each session; this is the manual escape hatch.
reap-sandboxes:
    uv run python -c "from openhands_adapter import reap_orphan_sandboxes as r; print('stopped:', r() or 'nothing')"

# One-time: install the bridge as a `systemctl --user` unit + a narrow sudoers
# rule, so the chat client's "Start Session" brings the stack up without a
# terminal (WP08f). Asks for sudo once.
install-stack:
    bash infra/scripts/install-desktop-stack.sh

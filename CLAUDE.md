# agenticenv-agent — notes for Claude Code

The autonomous-agent half of AgenticEnv, split out on 2026-12-07: `packages/openhands_adapter`
(OpenHands SDK + Docker sandbox driving `llama-server`) and `packages/openhands-bridge` (WebSocket
server exposed to a chat client). **Dormant**: kept for reuse, not in active development.

**Related repositories**:
- [`AgenticEnv`](https://github.com/HadrienT/AgenticEnv): the RAG / MCP side, in service. This
  repository depends on its `corelib` and `agentmem` (git dependencies pinned in `pyproject.toml`),
  its MCP servers, its PostgreSQL schema and its `llama-server`. Its checkout is expected at
  `~/AgenticEnv` (`AGENTICENV_ROOT` overrides it).
- [`agenticenv-chat`](https://github.com/HadrienT/agenticenv-chat): the VS Code extension that talks
  to the bridge. The wire protocol is `packages/openhands-bridge/src/openhands_bridge/protocol.py`,
  manually mirrored in `agenticenv-chat/src/protocol.ts` (drift test on the client side, and the
  `protocol-drift` CI job here).

## Tracking work: GitHub Issues, no handoff markdown

Issues of this repository, AgenticEnv and agenticenv-chat. A task for another repository →
`gh issue create --repo HadrienT/<repo> …`, never a markdown handoff file. Labels: `cross-repo`,
`blocked`, `needs-verification`, `from-bridge` / `from-client`. Large pieces of design stay in
`blueprint/wp/*.md`.

## Commands

| | |
|---|---|
| `just lint` | ruff + `mypy --strict` + import-linter: **green before any commit** |
| `just test` | pytest (excluding `integration` / `e2e`) |
| `just test-integration` | with PostgreSQL and AgenticEnv's migrations, on an `agenticenv_test` database rebuilt at each run |
| `just bench-agent <label>` | agent benchmark (Docker + `llama-server`, several minutes per task) |
| `just test-e2e` | OpenHands smoke test (Docker + `llama-server` required, outside CI) |
| `just run-bridge` | runs the WebSocket bridge on `127.0.0.1:8300` |
| `just build-agent-image` | sandbox image, built from the AgenticEnv checkout |

## Miscellaneous

- **Language: English by default** for code, comments, commits, PRs, issues and docs. The
  conversation follows the maintainer's language. `blueprint/` is historically in French: new
  content is in English.
- **Fragile Docker networking on the dev host**: a veth teardown on the default `docker0` bridge
  has already frozen the host and cut the whole LAN. Never a bulk `docker rm -f`; act one container
  at a time, explaining the blast radius. See AgenticEnv issue #8.
- **The bridge user service runs from this checkout** (`agenticenv-bridge.service`,
  `WorkingDirectory=%h/agenticenv-agent`): leave `~/agenticenv-agent` on `main`.
- `configs/models.yaml`, `configs/mcp/` and `configs/agentmem.yaml` are copies of AgenticEnv's;
  see `configs/README.md`.
- Commits: go through a branch, not directly on `main`. End commit messages with
  `Co-Authored-By: Claude <noreply@anthropic.com>`.

## OpenHands sandbox (the agent running in the container)

Image `agenticenv/agent:latest`, built by `just build-agent-image` from
`ghcr.io/openhands/agent-server:1.21.0-python` (Debian 13). The container is **new at each session,
discarded at the end**. Provided: Python 3.13 + `uv`/pip/poetry, Node 20 + npm, `gcc`/`g++`/`make`,
`cmake`/`ninja`, `rg`/`fd`, `clangd`, **`nvcc`**, git, `curl`/`wget`/`jq`, tmux, **passwordless
`sudo`**, outbound Internet. Not provided: `vim`, rust/go/java.

- **CUDA**: nvcc **compiles** without a GPU; running CUDA code requires `enable_gpu: true` in
  `configs/openhands.yaml` (VRAM contention with `llama-server`).
- **Web**: no browsing tool (`enable_browser=False`); use `curl`/`wget`/`pip` in the terminal.

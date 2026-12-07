# agenticenv-agent

The autonomous-agent half of AgenticEnv: an [OpenHands](https://github.com/OpenHands/OpenHands)
agent in a disposable Docker sandbox, driven by a local `llama-server`, and a WebSocket bridge that
a chat client ([`agenticenv-chat`](https://github.com/HadrienT/agenticenv-chat)) talks to.

It was split out of [AgenticEnv](https://github.com/HadrienT/AgenticEnv) on 2026-12-07, with its
history. AgenticEnv kept what is in service: the knowledge base (RAG pipeline), the MCP servers and
the shared kernel. This repository is dormant. It is kept so it can be reused for another use case.

## Architecture

```mermaid
flowchart LR
    client["VS Code extension<br/>agenticenv-chat"] -->|"WebSocket :8300"| bridge["openhands-bridge"]
    bridge --> adapter["openhands_adapter"]
    adapter --> sandbox["Docker sandbox<br/>OpenHands agent-server"]
    sandbox -->|"llama-bridge :8001"| llm["llama-server<br/>127.0.0.1:8000"]
    sandbox -->|"MCP over HTTP"| mcp["AgenticEnv MCP servers"]
```

**Sandboxed sessions.** The user's folder is mounted read-only and the agent works on a full copy
inside the container, with a Git checkpoint at each turn. Changes reach the real repository only
through an explicit apply request. The copy is discarded with the container.

## What it needs from AgenticEnv

| Need | How |
|---|---|
| `corelib` and `agentmem` | git dependencies pinned to an AgenticEnv commit (`[tool.uv.sources]` in `pyproject.toml`) |
| Knowledge MCP servers (`kbase`, `agentmem`) | running on the host, started by AgenticEnv's `just install-services` |
| Code MCP servers in the sandbox (`cppdev`, `codeintel`, `qmharness`) | `just build-agent-image` uses an AgenticEnv checkout as the build context |
| PostgreSQL and its schema | AgenticEnv's `just db-up` and `just migrate` |
| `llama-server` | AgenticEnv (`configs/models.yaml`, `just llm-use`) |

AgenticEnv is expected at `~/AgenticEnv`. Set `AGENTICENV_ROOT` otherwise.

`configs/models.yaml`, `configs/mcp/*.yaml` and `configs/agentmem.yaml` are copies of AgenticEnv's
files: see [`configs/README.md`](configs/README.md).

## Repository layout

| Path | Contents |
|---|---|
| `packages/openhands_adapter` | OpenHands SDK adapter: Docker sandbox, working copy, agent profiles, benchmark runner |
| `packages/openhands-bridge` | WebSocket server for the chat client; wire protocol in `openhands_bridge/protocol.py` |
| `agents/` | Agent profiles, prompts, and the template dropped into a project (hooks, skills, `AGENTS.md`) |
| `benchmarks/agent` | Agent benchmark tasks and results (`just bench-agent`) |
| `benchmarks/comparison` | Agent vs. Claude Code comparison on quant-modeling tasks |
| `configs/` | `openhands.yaml`, llama-bridge templates, copies of AgenticEnv configs |
| `infra/` | Sandbox image, bridge user unit, sudoers rule, installer, render scripts |
| `blueprint/wp/` | Design documents: WP08 (a–f), WP11, WP12, WP17 |
| `docs/runbook.md` | Install on top of AgenticEnv, operations, incidents |

## Commands

```bash
just setup          # uv sync --all-packages
just lint           # ruff, mypy --strict, import-linter
just test           # unit tests
just test-integration   # with PostgreSQL, AgenticEnv's migrations
just run-bridge     # 127.0.0.1:8300
just build-agent-image
just bench-agent <label>
just install-stack  # bridge as a user unit + sudoers rule
```

## License

See [LICENSE](LICENSE).

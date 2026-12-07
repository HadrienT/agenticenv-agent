# configs/

| File | Owner |
|---|---|
| `openhands.yaml` | this repository |
| `llama-bridge.socket.j2`, `llama-bridge.service.j2` | this repository |
| `models.yaml` | **copy** of AgenticEnv's model registry (the bridge lists the served models from it) |
| `mcp/*.yaml` | **copy** of AgenticEnv's MCP server configs (the bridge's MCP picker and the sandbox's MCP wiring) |
| `agentmem.yaml` | **copy** of AgenticEnv's agentmem config (the bridge records and recalls episodes) |

The copies were taken at the split (2026-12-07). AgenticEnv stays the source of truth: when a
server, a port or a model changes there, copy the file again.

# Runbook — agenticenv-agent

Everything here runs on top of AgenticEnv, which must be up first: PostgreSQL (`just db-up`,
`just migrate`), `llama-server` on the `code` profile (`just llm-use code`), and the host services
(`just install-services`, which starts the kbase and agentmem MCP servers over HTTP and the
embedding models). Check with `just healthcheck` in AgenticEnv.

## Install the bridge

```bash
git clone https://github.com/HadrienT/agenticenv-agent ~/agenticenv-agent
cd ~/agenticenv-agent
ln -s ~/AgenticEnv/.env .env        # same settings and secrets as AgenticEnv
just setup
just install-stack                  # bridge user unit + sudoers rule (sudo once)
systemctl --user start agenticenv-bridge
```

The sandbox needs to reach `llama-server` through the llama-bridge proxy:
`just render-llama-bridge` prints the commands to install it (sudo).

Code tools in the sandbox (5.9 GB image, built from the AgenticEnv checkout; then set
`sandbox.image` and `sandbox.code_tools` in `configs/openhands.yaml`):

```bash
just build-agent-image
```

The chat client is [`agenticenv-chat`](https://github.com/HadrienT/agenticenv-chat):

```bash
npm run package && code --install-extension agenticenv-chat-*.vsix --force
# then Developer: Reload Window
```

After changing an MCP server, a port or a model in AgenticEnv, copy the matching file into
`configs/` (see `configs/README.md`) and restart the bridge.

## OpenHands CLI, headless (WP08)

One-time install:

```bash
uv tool install openhands --python 3.12   # ~/.local/bin/openhands (+ openhands-acp)
export PATH="$HOME/.local/bin:$PATH"      # add to shell profile
export OPENHANDS_SUPPRESS_BANNER=1        # required for scripted/headless use
```

Render LLM + MCP config (idempotent, safe to re-run after changing
`configs/models.yaml` or `configs/mcp/*.yaml`, or after restarting `llama-server`):

```bash
just render-openhands-config     # MCP servers run from $AGENTICENV_ROOT (~/AgenticEnv)
openhands mcp list      # confirm all 4 servers (agentmem, codeintel, cppdev, kbase) enabled
```

Run a task (CLI headless — **no Docker sandbox in this mode**, see
`blueprint/wp/WP08-openhands-integration.md` §5 for why, and what mitigates it):

```bash
cd /srv/repos/<project>            # never run from a directory with secrets/credentials
openhands --headless --json -t "..." > /tmp/run.jsonl 2>/tmp/run.err
```

Apply the reusable hooks/skills template to a new target repo before any
autonomous task (blocks `git push`/merge/force/`reset --hard`/`rm -rf` and secret
paths via a `PreToolUse` hook — required since headless mode always auto-approves):

```bash
cp -r agents/openhands-template/.openhands agents/openhands-template/.agents \
      agents/openhands-template/AGENTS.md.template /srv/repos/<project>/
mv /srv/repos/<project>/AGENTS.md.template /srv/repos/<project>/AGENTS.md
# then edit AGENTS.md with real repo content, per agents/openhands-template/README.md
```

## Reattaching to conversations

Reattaching to conversations (WP08e, #10) is off. The code is tested against a fake sandbox
only, and it changes how long containers live on `docker0`, so check it on a real one first,
with no other session open:

1. Set `sandbox.persistent_conversations: true` in `configs/openhands.yaml`, restart the bridge.
2. Start a conversation, edit a file, start a second one, then `resume` the first: the agent
   must remember the first exchange.
3. Reload VS Code: the session must come back on the same container (`docker ps`).
4. Restart the bridge, then `resume`: the agent-server must rehydrate the conversation from
   `~/.local/share/agenticenv/sandbox/conversations`. If it does not, WP08e §3 plans a replay of
   the client's transcript instead.
5. Leave it idle for 15 minutes: the container must be gone.

## Measuring the agent

`just bench-agent <label>` (Docker + `llama-server`, minutes per task). Results go to the `eval`
schema of AgenticEnv's database.

## Incidents

| Symptom | Likely cause | Action |
|---|---|---|
| OpenHands MCP server crashes with `corelib.errors.ConfigError` at startup | registered with `uv run --project` instead of `--directory` — `corelib.config.Settings` resolves `.env` relative to CWD | re-run `render-openhands-config.sh` (uses `--directory`) |
| OpenHands MCP client raises `pydantic_core.ValidationError` parsing a JSONRPC message | a server logged to stdout, corrupting the stdio JSON-RPC stream | ensure `corelib.logging` writes to stderr (already the case; check for stray `print()` in any new MCP server code) |
| Sandboxes left behind after a crash | the bridge died mid-session | `just reap-sandboxes` (one container at a time; never a bulk `docker rm -f`, see AgenticEnv #8) |

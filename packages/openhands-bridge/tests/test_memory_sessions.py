"""WP14 §2 acceptance: two successive sessions on one subject, the second gets the first
one's lesson, however the first one ended. The real bridge, over a real WebSocket, with a
real database and the real HTTP clients of the LLM and the embedder; only the sandbox and
the two model servers are fake. The real models: AgenticEnv's docs/runbook.md."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import threading
from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from agentmem.config import load_agentmem_config
from agentmem.embeddings import HashingEmbedder
from corelib.config import reset_settings_cache
from corelib.db import apply_migrations, session_scope
from openhands_bridge import memory
from openhands_bridge import server as srv
from openhands_bridge.auth import token_path
from sqlalchemy import text
from websockets.asyncio.client import ClientConnection, connect

from openhands_adapter import ConversationStateUpdateEvent

pytestmark = pytest.mark.integration

_LESSON = "Register new pricers with register_pricer."
_ANSWER = json.dumps({"summary": "Added a pricer.", "lessons": [_LESSON], "tags": ["pricer"]})
_HANG = "keep working"


class _Models(BaseHTTPRequestHandler):
    """llama-server and the embedding server, in one."""

    embedder = HashingEmbedder(dim=1024)

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply: dict[str, Any]
        if self.path.endswith("/embeddings"):
            reply = {"data": [{"embedding": self.embedder.embed(body["input"][0])}]}
        else:
            reply = {"choices": [{"message": {"content": _ANSWER}}]}
        raw = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_: object) -> None:
        pass


def _session_type(prompts: list[str]) -> type:
    class FakeSession:
        run_timeout_s = 0
        context_window = 1
        llm_source = "fake"
        read_only = False
        working_copy = None

        def __init__(self, **kwargs: Any) -> None:
            self.callbacks = kwargs["callbacks"]
            self.project_path = Path(kwargs["project_path"])
            self.workspace = SimpleNamespace(git_changes=lambda _path: [])
            stats = SimpleNamespace(
                accumulated_token_usage=None, token_usages=[], accumulated_cost=0.0
            )
            self.conversation = SimpleNamespace(
                id="fake",
                state=SimpleNamespace(
                    events=[], refresh_from_server=lambda: {"execution_status": "running"}
                ),
                conversation_stats=SimpleNamespace(get_combined_metrics=lambda: stats),
                pause=lambda: self._status("paused"),
                reject_pending_actions=lambda: None,
            )

        def _status(self, value: str) -> None:
            for callback in self.callbacks:
                callback(ConversationStateUpdateEvent(key="execution_status", value=value))

        def final_text(self) -> str:
            return "done"

        def fall_back_to_green(self, *, timed_out: bool = False) -> list[str]:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def send(self, prompt: str, *, blocking: bool = True) -> None:
            prompts.append(prompt)
            if _HANG not in prompt:
                self._status("finished")

    return FakeSession


@pytest.fixture
def model_servers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Models)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    config = load_agentmem_config()
    config.embeddings.base_url = url
    config.episodic.min_similarity = 0.2  # word overlap scores lower than bge-m3
    monkeypatch.setattr(memory, "load_agentmem_config", lambda: config)
    monkeypatch.setenv("AGX_LLM_BASE_URL", url)
    reset_settings_cache()
    yield
    server.shutdown()
    monkeypatch.undo()
    reset_settings_cache()


@pytest.fixture
def prompts(model_servers: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """What the agent was sent, turn after turn."""
    apply_migrations()
    with session_scope() as session:
        session.execute(text("TRUNCATE mem.episode_actions, mem.artifacts, mem.episodes"))
    sent: list[str] = []
    config = SimpleNamespace(
        llm=SimpleNamespace(stream=False), sandbox=SimpleNamespace(persistent_conversations=False)
    )
    monkeypatch.setattr(srv, "reap_orphan_sandboxes", lambda _keep=None: [])
    monkeypatch.setattr(srv, "load_openhands_config", lambda: config)
    monkeypatch.setattr(srv, "build_mcp_config", lambda _selected, _config: ({}, []))
    monkeypatch.setattr(srv, "AgentSession", _session_type(sent))
    monkeypatch.setattr(srv, "_session_owner", None)
    monkeypatch.setattr(srv, "_sandbox", None)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return sent


@pytest_asyncio.fixture
async def bridge(
    prompts: list[str], monkeypatch: pytest.MonkeyPatch, unused_tcp_port: int
) -> AsyncIterator[asyncio.Task[None]]:
    monkeypatch.setenv("AGX_OPENHANDS_BRIDGE_PORT", str(unused_tcp_port))
    # Without the bridge's own handler, a SIGTERM must fail the test, not end pytest.
    previous = signal.signal(signal.SIGTERM, signal.SIG_IGN)
    task = asyncio.create_task(srv._run_server())
    yield task
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    signal.signal(signal.SIGTERM, previous)


async def _open(project: Path) -> ClientConnection:
    url = f"ws://127.0.0.1:{os.environ['AGX_OPENHANDS_BRIDGE_PORT']}"
    for _ in range(100):
        try:
            token = token_path().read_text()
            ws = await connect(url, additional_headers={"Authorization": f"Bearer {token}"})
            break
        except OSError:
            await asyncio.sleep(0.05)
    else:
        raise AssertionError("the bridge does not listen")
    project.mkdir(exist_ok=True)
    await ws.send(json.dumps({"type": "start_session", "project_path": str(project)}))
    await _until(ws, "session_started")
    return ws


async def _until(ws: ClientConnection, wanted: str) -> dict[str, Any]:
    while True:
        message = json.loads(await asyncio.wait_for(ws.recv(), 15))
        if message["type"] == wanted:
            return dict(message)


async def _say(ws: ClientConnection, message: str, until: str = "turn_finished") -> dict[str, Any]:
    await ws.send(json.dumps({"type": "user_message", "text": message}))
    return await _until(ws, until)


def _statuses() -> list[str]:
    with session_scope() as session:
        return list(session.execute(text("SELECT status FROM mem.episodes")).scalars())


async def _episode_status() -> str:
    for _ in range(100):
        if statuses := _statuses():
            assert len(statuses) == 1
            return statuses[0]
        await asyncio.sleep(0.1)
    raise AssertionError("no episode was written")


async def test_the_second_session_gets_the_lesson_of_the_first(
    bridge: asyncio.Task[None], prompts: list[str], tmp_path: Path
) -> None:
    async with await _open(tmp_path / "library") as ws:
        await _say(ws, "add a barrier pricer")
    assert await _episode_status() == "success"

    async with await _open(tmp_path / "library") as ws:
        await _say(ws, "add a lookback pricer")

    assert _LESSON not in prompts[0]
    assert _LESSON in prompts[1]
    assert prompts[1].endswith("</past_experience>\n\nadd a lookback pricer")


@pytest.mark.parametrize(
    ("ending", "status"),
    [("disconnect", "abandoned"), ("cancel", "abandoned"), ("timeout", "failure")],
)
async def test_a_session_cut_short_leaves_an_episode(
    bridge: asyncio.Task[None], prompts: list[str], tmp_path: Path, ending: str, status: str
) -> None:
    ws = await _open(tmp_path / "library")
    turn = await _say(ws, _HANG, until="turn_started")
    while not prompts:
        await asyncio.sleep(0.05)
    if ending == "disconnect":
        ws.transport.abort()
    elif ending == "cancel":
        await ws.send(json.dumps({"type": "cancel_turn", "turn_id": turn["turn_id"]}))
    if ending != "disconnect":
        await _until(ws, "turn_finished")  # the fake allows a turn no time at all
        await ws.close()

    assert await _episode_status() == status


async def test_stopping_the_bridge_writes_the_open_session(
    bridge: asyncio.Task[None], tmp_path: Path
) -> None:
    ws = await _open(tmp_path / "library")
    await _say(ws, "add a barrier pricer")

    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(bridge, 15)

    assert _statuses() == ["success"]

"""Contract of the MCP calendar server, as an MCP client sees it.

As a user I want the calendar server to start and offer its tools after a dependency upgrade,
so that my MCP client keeps working.

Offline: the Google credential paths point into an empty directory, so no real calendar is reached.
Only the client API that mcp 1.x and 2.x share is used, and results are read in their wire (camelCase) form.
"""

import json
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.shared.memory import create_client_server_memory_streams

from mcp_calendar import calendar_server

REPO_ROOT = Path(__file__).parent.parent
SERVER_COMMANDS = {
    "module": ["-m", "mcp_calendar"],
    "console-script": ["-c", "from mcp_calendar.calendar_server import main_sync; main_sync()"],
    "start-script": [str(REPO_ROOT / "scripts" / "start_mcp_calendar_server.py")],
}
TOOL_NAMES = {
    "list_calendars",
    "read_calendar_events",
    "summarize_calendar_events",
    "create_calendar_event",
    "write_calendar_events",
    "detect_duplicates_conflicts",
    "edit_calendar_event",
    "delete_calendar_event",
}
EVENT = {"summary": "Review", "start_time": "2026-03-02T09:00:00", "end_time": "2026-03-02T10:00:00"}


@pytest.fixture
def no_credentials(monkeypatch, tmp_path):
    """Point the server at credential files that do not exist."""
    monkeypatch.setenv("GOOGLE_CREDENTIALS_PATH", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("GOOGLE_TOKEN_PATH", str(tmp_path / "token.json"))
    monkeypatch.setattr(calendar_server, "_calendar_service", None)
    monkeypatch.setattr(calendar_server, "_uploader", None)


@asynccontextmanager
async def connected_session():
    """Yield a client session connected to the server object in this process."""
    app = calendar_server.app
    async with create_client_server_memory_streams() as (client_streams, server_streams):
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(app.run, server_streams[0], server_streams[1], app.create_initialization_options())
            async with ClientSession(*client_streams) as session:
                await session.initialize()
                yield session
            tasks.cancel_scope.cancel()


async def call(name: str, arguments: dict) -> tuple[bool, str]:
    """Call a tool and return its error flag and text."""
    async with connected_session() as session:
        result = (await session.call_tool(name, arguments)).model_dump(by_alias=True)
    return result["isError"], result["content"][0]["text"]


async def test_server_lists_all_tools(no_credentials):
    async with connected_session() as session:
        tools = (await session.list_tools()).model_dump(by_alias=True)["tools"]

    assert {tool["name"] for tool in tools} == TOOL_NAMES
    assert all(tool["inputSchema"]["type"] == "object" for tool in tools)


async def test_create_event_returns_the_event(no_credentials):
    is_error, text = await call("create_calendar_event", EVENT)

    assert not is_error
    assert json.loads(text)["event"]["summary"] == "Review"


async def test_missing_required_argument_is_rejected(no_credentials):
    is_error, text = await call("create_calendar_event", {"summary": "Review"})

    assert is_error
    assert "start_time" in text


async def test_wrong_argument_type_is_rejected(no_credentials):
    is_error, text = await call("write_calendar_events", {"events": "not a list"})

    assert is_error
    assert "array" in text


async def test_unknown_tool_is_reported(no_credentials):
    _, text = await call("no_such_tool", {})

    assert json.loads(text) == {"error": "Unknown tool: no_such_tool", "tool": "no_such_tool"}


async def test_failing_tool_reports_the_reason(no_credentials):
    _, text = await call("list_calendars", {})

    assert "Credentials file not found" in json.loads(text)["error"]


@pytest.mark.parametrize("command", SERVER_COMMANDS.values(), ids=SERVER_COMMANDS.keys())
async def test_entry_point_serves_over_stdio(command, no_credentials):
    params = StdioServerParameters(command=sys.executable, args=command, env=dict(os.environ))

    with anyio.fail_after(60):
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                tools = await session.list_tools()

    assert {tool.name for tool in tools.tools} == TOOL_NAMES


@pytest.mark.parametrize("command", SERVER_COMMANDS.values(), ids=SERVER_COMMANDS.keys())
def test_entry_point_keeps_stdout_for_the_protocol(command, no_credentials):
    finished = subprocess.run([sys.executable, *command], input="", capture_output=True, text=True, timeout=60)

    assert finished.returncode == 0, finished.stderr
    assert finished.stdout == ""

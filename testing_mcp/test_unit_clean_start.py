"""The server must start and list its tools on a machine that has never seen it:
an empty home directory, no hosts file, and even a hosts-file location it can't
write to. Registry scanners (e.g. VerifyMCP) install the package into a bare
sandbox, run it, and score it on `initialize` + `tools/list`; a server that exits
there gets most of its categories zeroed.

No SSH host and no .env needed.
"""
import os
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

SRC = str(Path(__file__).resolve().parent.parent / "src")
EXPECTED_TOOL_COUNT = 46


def _clean_env(home: Path) -> dict:
    """A minimal environment: only what Python needs to run, plus an empty home."""
    keep = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "LANG")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update({
        "HOME": str(home),
        "USERPROFILE": str(home),
        "PYTHONPATH": SRC,
        "PYTHONIOENCODING": "utf-8",
    })
    return env


async def _list_tools(cwd: Path, home: Path, extra_args=()):
    transport = StdioTransport(
        command=sys.executable,
        args=["-m", "cygnus_ssh_mcp.server", *extra_args],
        env=_clean_env(home),
        cwd=str(cwd),
    )
    async with Client(transport) as client:
        return await client.list_tools()


@pytest.mark.asyncio
async def test_starts_with_empty_home_and_no_hosts_file(tmp_path):
    home = tmp_path / "home"
    work = tmp_path / "work"
    home.mkdir()
    work.mkdir()

    tools = await _list_tools(work, home)

    assert len(tools) == EXPECTED_TOOL_COUNT
    # First start creates the default hosts file in the working directory
    # (the fallback when ~/.mcp_ssh_hosts.toml doesn't exist).
    created = work / "mcp_ssh_hosts.toml"
    assert created.exists()
    if os.name != "nt":
        assert (created.stat().st_mode & 0o777) == 0o600


@pytest.mark.asyncio
async def test_starts_when_hosts_file_cannot_be_created(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    unwritable = tmp_path / "does" / "not" / "exist" / "hosts.toml"

    tools = await _list_tools(tmp_path, home, ["--config", str(unwritable)])

    assert len(tools) == EXPECTED_TOOL_COUNT
    assert not unwritable.exists()


def test_config_argument_expands_the_home_directory(monkeypatch, tmp_path):
    """MCP clients start the server without a shell, so `--config ~/hosts.toml` arrives
    with the `~` still in it (1.7.0: the server created a folder literally named '~')."""
    import sys
    from cygnus_ssh_mcp import server
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["cygnus-ssh-mcp", "--config", "~/my_hosts.toml"])
    monkeypatch.setattr(server, "host_manager", server.host_manager)
    monkeypatch.setattr(server, "_default_host_manager", server._default_host_manager)
    monkeypatch.setattr(server, "max_foreground_wait", server.max_foreground_wait)
    monkeypatch.setattr(server.mcp, "run", lambda *a, **k: None)
    server.main()
    assert server.host_manager.config_path == tmp_path / "my_hosts.toml"
    assert (tmp_path / "my_hosts.toml").exists()
    assert not (tmp_path / "~").exists()

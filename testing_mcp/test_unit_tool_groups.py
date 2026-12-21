"""Tool groups (2.0.0): `--tools` / MCP_SSH_TOOLS offer a subset of the 46 tools."""
import subprocess
import sys

import pytest

from cygnus_ssh_mcp.tool_annotations import _TOOLS, GROUPS, tools_for


def test_every_tool_is_in_exactly_one_group():
    seen = [name for group in GROUPS.values() for name in group]
    assert sorted(seen) == sorted(_TOOLS)


def test_core_is_what_a_session_cannot_do_without():
    core = GROUPS['core']
    for name in ('ssh_conn_connect', 'ssh_conn_status', 'ssh_host_disconnect', 'ssh_host_list',
                 'ssh_cmd_run', 'ssh_cmd_check_status', 'ssh_task_launch', 'ssh_file_transfer'):
        assert name in core
    assert len(core) == 20


@pytest.mark.parametrize("selection, count", [
    (None, 46), ("", 46), ("all", 46), ("ALL", 46), ("core", 20), ("core,files", 31),
    ("files", 31), (" files , dirs ", 42), ("history,archives", 24), ("core,all", 46),
])
def test_tools_for(selection, count):
    tools = tools_for(selection)
    assert len(tools) == count
    assert GROUPS['core'] <= tools


def test_unknown_group_names_the_valid_ones():
    with pytest.raises(ValueError) as info:
        tools_for("core,filez")
    assert "filez" in str(info.value) and "files" in str(info.value)


def _in_a_fresh_process(selection):
    code = ("import asyncio, logging, sys; logging.disable(logging.CRITICAL); "
            "from cygnus_ssh_mcp import server; "
            f"server._apply_tool_selection({selection!r}); "
            "print(','.join(sorted(t.name for t in asyncio.run(server.mcp.list_tools()))))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-500:]
    return out.stdout.strip().splitlines()[-1].split(',')


def test_the_server_offers_only_the_selected_tools():
    offered = _in_a_fresh_process("core")
    assert sorted(offered) == sorted(GROUPS['core'])
    assert 'ssh_file_write' not in offered and 'ssh_dir_delete' not in offered


def test_the_default_offers_everything():
    assert len(_in_a_fresh_process(None)) == 46

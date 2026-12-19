"""Every tool publishes MCP annotations (1.7.0), and they classify tools correctly:
clients use readOnlyHint/destructiveHint to decide what needs confirmation.
No SSH host needed."""
import pytest
from fastmcp import Client

from cygnus_ssh_mcp import tool_annotations
from cygnus_ssh_mcp.server import mcp

# Spot checks that must never drift, whatever else changes in the table.
MUST_BE_READ_ONLY = {"ssh_file_read", "ssh_file_stat", "ssh_dir_list_files_basic",
                     "ssh_dir_search_files_content", "ssh_cmd_history", "ssh_host_list"}
MUST_BE_DESTRUCTIVE = {"ssh_cmd_run", "ssh_task_launch", "ssh_dir_delete", "ssh_dir_remove",
                       "ssh_dir_batch_delete_files", "ssh_file_write", "ssh_file_move",
                       "ssh_dir_copy", "ssh_archive_extract", "ssh_host_remove",
                       "ssh_cmd_kill", "ssh_task_kill", "ssh_file_transfer", "ssh_dir_transfer"}


@pytest.fixture(scope="module")
async def tools():
    async with Client(mcp) as client:
        return {t.name: t for t in await client.list_tools()}


async def test_every_tool_is_annotated(tools):
    assert len(tools) == 46
    assert set(tools) == set(tool_annotations._TOOLS)
    for name, tool in tools.items():
        a = tool.annotations
        assert a is not None, name
        assert a.title, name
        assert a.readOnlyHint is not None, name
        assert a.openWorldHint is not None, name
        if not a.readOnlyHint:
            assert a.destructiveHint is not None, name


async def test_classification(tools):
    for name in MUST_BE_READ_ONLY:
        assert tools[name].annotations.readOnlyHint is True, name
    for name in MUST_BE_DESTRUCTIVE:
        a = tools[name].annotations
        assert a.readOnlyHint is False and a.destructiveHint is True, name
    for name in tool_annotations.ADDITIVE:
        a = tools[name].annotations
        assert a.readOnlyHint is False and a.destructiveHint is False, name


async def test_config_only_tools_are_closed_world(tools):
    for name in ("ssh_host_list", "ssh_conn_add_host", "ssh_host_update", "ssh_host_remove",
                 "ssh_host_use_config", "list_tools"):
        assert tools[name].annotations.openWorldHint is False, name
    assert tools["ssh_cmd_run"].annotations.openWorldHint is True


def test_unknown_tool_raises():
    with pytest.raises(KeyError, match="annotations"):
        tool_annotations.annotations_for("ssh_not_a_tool")

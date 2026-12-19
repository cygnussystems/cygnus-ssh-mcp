"""MCP tool annotations for every tool (1.7.0).

Clients use these to tell reading from changing: a client that trusts this server
can skip confirmation for read-only tools and ask before destructive ones. Without
them the MCP spec's defaults apply (readOnlyHint false, destructiveHint true), so
ssh_file_read looked exactly as dangerous as ssh_dir_delete.

Classes:
- READ_ONLY: never changes anything, local or remote.
- ADDITIVE: changes state but doesn't destroy or overwrite anything.
- DESTRUCTIVE: can delete, overwrite, run arbitrary commands, or kill processes.

openWorldHint is true for tools that act on a remote host, false for the ones that
only touch this server's own host configuration.

server.ssh_tool() looks each tool up here, so a tool missing from this table fails
at import time instead of shipping without annotations.
"""
from __future__ import annotations

from mcp.types import ToolAnnotations

# name: (title, class, idempotent, open_world)
_TOOLS = {
    # Connection and host management
    "list_tools": ("List tools", "read", True, False),
    "ssh_conn_is_connected": ("Check connection", "read", True, True),
    "ssh_conn_connect": ("Connect to host", "add", True, True),
    "ssh_conn_add_host": ("Add host", "add", False, False),
    "ssh_host_update": ("Update host", "destructive", True, False),
    "ssh_host_list": ("List hosts", "read", True, False),
    "ssh_host_remove": ("Remove host", "destructive", True, False),
    "ssh_host_use_config": ("Use host config file", "add", True, False),
    "ssh_host_disconnect": ("Disconnect", "add", True, True),
    "ssh_conn_status": ("Connection status", "read", True, True),
    "ssh_conn_host_info": ("Host information", "read", True, True),
    "ssh_conn_verify_sudo": ("Verify sudo", "read", True, True),
    # Commands
    "ssh_cmd_run": ("Run command", "destructive", False, True),
    "ssh_cmd_check_status": ("Check command status", "read", True, True),
    "ssh_cmd_output": ("Read command output", "read", True, True),
    "ssh_cmd_kill": ("Kill command", "destructive", True, True),
    "ssh_cmd_history": ("Command history", "read", True, True),
    "ssh_cmd_clear_history": ("Clear command history", "add", True, False),
    # Background tasks
    "ssh_task_launch": ("Launch background task", "destructive", False, True),
    "ssh_task_status": ("Task status", "read", True, True),
    "ssh_task_kill": ("Kill task", "destructive", True, True),
    # Files
    "ssh_file_read": ("Read file", "read", True, True),
    "ssh_file_write": ("Write file", "destructive", True, True),
    "ssh_file_stat": ("File information", "read", True, True),
    "ssh_file_find_lines_with_pattern": ("Find lines in file", "read", True, True),
    "ssh_file_get_context_around_line": ("Show lines around a match", "read", True, True),
    "ssh_file_replace_line": ("Replace line", "destructive", False, True),
    "ssh_file_replace_line_multi": ("Replace line with several", "destructive", False, True),
    "ssh_file_insert_lines_after_match": ("Insert lines", "destructive", False, True),
    "ssh_file_delete_line_by_content": ("Delete line", "destructive", False, True),
    "ssh_file_copy": ("Copy file", "destructive", True, True),
    "ssh_file_move": ("Move file", "destructive", False, True),
    "ssh_file_transfer": ("Transfer file", "destructive", True, True),
    # Directories
    "ssh_dir_mkdir": ("Create directory", "add", True, True),
    "ssh_dir_remove": ("Remove empty directory", "destructive", True, True),
    "ssh_dir_delete": ("Delete directory tree", "destructive", True, True),
    "ssh_dir_batch_delete_files": ("Delete matching files", "destructive", True, True),
    "ssh_dir_list_files_basic": ("List directory", "read", True, True),
    "ssh_dir_list_advanced": ("List directory (detailed)", "read", True, True),
    "ssh_dir_search_glob": ("Find files by name", "read", True, True),
    "ssh_dir_search_files_content": ("Search file contents", "read", True, True),
    "ssh_dir_calc_size": ("Directory size", "read", True, True),
    "ssh_dir_copy": ("Copy directory", "destructive", True, True),
    "ssh_dir_transfer": ("Transfer directory", "destructive", True, True),
    # Archives
    "ssh_archive_create": ("Create archive", "add", False, True),
    "ssh_archive_extract": ("Extract archive", "destructive", True, True),
}

READ_ONLY = frozenset(n for n, (_, c, _, _) in _TOOLS.items() if c == "read")
ADDITIVE = frozenset(n for n, (_, c, _, _) in _TOOLS.items() if c == "add")
DESTRUCTIVE = frozenset(n for n, (_, c, _, _) in _TOOLS.items() if c == "destructive")


def annotations_for(name: str) -> ToolAnnotations:
    try:
        title, cls, idempotent, open_world = _TOOLS[name]
    except KeyError:
        raise KeyError(f"Tool {name!r} has no entry in tool_annotations._TOOLS - "
                       "every tool must declare its annotations") from None
    return ToolAnnotations(
        title=title,
        readOnlyHint=cls == "read",
        # destructiveHint/idempotentHint are only meaningful when readOnlyHint is false.
        destructiveHint=cls == "destructive" if cls != "read" else None,
        idempotentHint=idempotent if cls != "read" else None,
        openWorldHint=open_world,
    )

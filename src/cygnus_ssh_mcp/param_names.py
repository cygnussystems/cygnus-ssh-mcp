"""Parameter names callers guess.

A model that calls a tool from memory (after its context was compacted, or from habit)
often uses a near-miss name: `timeout`, `host_alias`, `username`, `key_path`. Pydantic's
answer, "Unexpected keyword argument", names neither the right parameter nor the valid
ones, and its "Missing required argument" line repeats the arguments that were sent -
which for ssh_conn_add_host can include a password.

This middleware runs before validation and:
- renames a guessed name when exactly one parameter of that tool can be meant;
- drops a few harmless extras (a `description` of the command);
- otherwise fails with a message that names the tool's real parameters, and never
  repeats an argument's value.

The tools' schemas are unchanged: the names below are accepted, not advertised.
"""
import difflib
import logging

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware

logger = logging.getLogger("SSH_MCP_Server")

# Names that mean the same thing. A guessed name is renamed to the one parameter of the
# called tool that is in the same group - only if there is exactly one.
_GROUPS = [
    {'path', 'file_path', 'dir_path', 'filepath', 'file', 'filename', 'directory', 'dir'},
    {'source', 'source_path', 'src', 'src_path'},
    {'destination', 'destination_path', 'dest', 'dest_path', 'dst', 'dst_path', 'target', 'target_path'},
    {'host_name', 'host', 'hostname', 'host_alias', 'alias', 'server'},
    {'user', 'username', 'user_name'},
    {'keyfile', 'key_path', 'key_file', 'keyfile_path', 'key_filename', 'private_key',
     'private_key_path', 'identity_file'},
    {'key_passphrase', 'passphrase'},
    {'use_sudo', 'sudo'},
    {'command', 'cmd'},
    {'handle_id', 'handle'},
]

# Where a group would be ambiguous for one tool (ssh_conn_add_host has both `host` and
# `alias`), say what is meant.
_PER_TOOL = {
    'ssh_conn_add_host': {'hostname': 'host', 'host_name': 'host', 'server': 'host',
                          'host_alias': 'alias'},
    # `alias` is a setting here (the new alias), so the group can't decide
    'ssh_host_update': {'host_name': 'host', 'hostname': 'host', 'server': 'host'},
}

# Extras that carry no instruction: dropped, not rejected.
_IGNORED = {
    'ssh_cmd_run': {'description'},
    'ssh_task_launch': {'description'},
}

# Guesses that can't be renamed because several parameters could be meant.
_EXPLAINED = {
    ('ssh_cmd_run', 'timeout'): (
        "ssh_cmd_run has three timeouts and none is called 'timeout': io_timeout (seconds "
        "of silence before the command is handed off; it keeps running), wait_timeout "
        "(longest this call waits; the command keeps running) and runtime_timeout (hard "
        "cap; the command is killed). Pass the one you mean."),
    ('ssh_task_launch', 'timeout'): (
        "ssh_task_launch has no timeout: it starts the command and returns at once. Wait "
        "for it with ssh_task_status(pid, wait_seconds=...)."),
}


# `host` means something else on these (a hostname, a configured host, the host to
# connect), so the server's hint about connected hosts doesn't apply
_NO_HINT = {'ssh_conn_add_host', 'ssh_conn_connect', 'ssh_host_update', 'ssh_host_remove'}


def _with_listed_values(arguments, properties, tool_name=''):
    """A value from a fixed list is matched ignoring case and spaces ('LF' for 'lf').
    Returns `arguments` itself when nothing changed. A text value that is not in the list
    is refused in a sentence (without repeating the value), not by the raw validation
    error."""
    changed = None
    for name, value in arguments.items():
        choices = (properties.get(name) or {}).get('enum')
        if choices and isinstance(value, str) and value not in choices:
            same = [c for c in choices if isinstance(c, str) and c.lower() == value.strip().lower()]
            if len(same) == 1:
                changed = changed if changed is not None else dict(arguments)
                changed[name] = same[0]
            elif all(isinstance(c, str) for c in choices):
                listing = ", ".join(repr(c) for c in choices)
                raise ToolError(f"{tool_name + ': ' if tool_name else ''}'{name}' must be one of "
                                f"{listing}. Nothing was run.")
    return changed if changed is not None else arguments


def resolve_arguments(tool_name, arguments, properties, required, missing_hints=None):
    """Return (arguments to use, list of (given, used) renames). Raise ToolError for a
    name that can't be resolved or a required parameter that is missing."""
    known = set(properties)
    unknown = [name for name in arguments if name not in known]
    if not unknown and all(name in arguments for name in required):
        return _with_listed_values(arguments, properties, tool_name), []

    resolved = {k: v for k, v in arguments.items() if k in known}
    renames, problems = [], []
    for name in unknown:
        if name in _IGNORED.get(tool_name, ()):
            continue
        if (tool_name, name) in _EXPLAINED:
            problems.append(_EXPLAINED[(tool_name, name)])
            continue
        target = _PER_TOOL.get(tool_name, {}).get(name)
        if target is None:
            candidates = {p for group in _GROUPS if name in group for p in group & known}
            target = candidates.pop() if len(candidates) == 1 else None
        if target is not None and target in known and target not in resolved:
            resolved[target] = arguments[name]
            renames.append((name, target))
            continue
        if target is not None:
            problems.append(f"'{name}' and '{target}' are the same parameter here; pass only '{target}'.")
            continue
        close = difflib.get_close_matches(name, sorted(known), n=2, cutoff=0.6)
        hint = f" Did you mean {' or '.join(repr(c) for c in close)}?" if close else ""
        problems.append(f"{tool_name} has no parameter '{name}'.{hint}")

    resolved = _with_listed_values(resolved, properties, tool_name)

    missing = [name for name in required if name not in resolved]
    if missing:
        problems.append(f"{tool_name} needs {', '.join(repr(m) for m in missing)}.")
        for name in missing:
            if name in (missing_hints or {}) and tool_name not in _NO_HINT:
                problems.append(missing_hints[name]())
    if problems:
        listing = ", ".join(f"{p} (required)" if p in required else p for p in properties)
        raise ToolError(" ".join(problems) + (f" Parameters of {tool_name}: {listing}."
                                               if listing else f" {tool_name} takes no parameters."))
    return resolved, renames


class ParameterNameMiddleware(Middleware):
    def __init__(self, missing_hints=None):
        """missing_hints: {parameter name: function returning a sentence to add when that
        required parameter is missing} - the server explains `host` this way."""
        super().__init__()
        self.missing_hints = missing_hints or {}

    async def on_call_tool(self, context, call_next):
        message = context.message
        arguments = message.arguments or {}
        try:
            tool = await context.fastmcp_context.fastmcp.get_tool(message.name)
            schema = tool.parameters or {}
        except Exception:
            return await call_next(context)  # unknown tool: let the server say so
        resolved, renames = resolve_arguments(
            message.name, arguments, schema.get('properties', {}), schema.get('required', []),
            self.missing_hints)
        if resolved is not arguments:
            for given, used in renames:
                logger.info(f"{message.name}: parameter '{given}' taken as '{used}'")
            context = context.copy(message=message.model_copy(update={'arguments': resolved}))
        return await call_next(context)

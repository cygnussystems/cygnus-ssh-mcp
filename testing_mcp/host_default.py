"""Test-only: give the existing tests' tool calls their `host`.

Since 2.0.0 every remote tool requires `host`. The ~770 calls in these suites were
written for one connection, and they are the proof that single-host behaviour is
unchanged - so instead of editing each, calls that name no host get the one connection
that is open (or the session's test host). A test that has two connections open, or
that tests `host` itself, passes it explicitly and is left alone.

The product has no such default: tests for a missing `host` use `call_without_default`.
"""
import fastmcp

from cygnus_ssh_mcp import server

_original_call_tool = fastmcp.Client.call_tool
_needs_host = None
fallback_host = None   # set by a conftest: the session's 'user@host'
# Tools whose own `host` parameter means something else, or that take none by default
_NEVER = {'ssh_conn_add_host', 'ssh_conn_connect', 'ssh_host_update', 'ssh_host_remove'}


async def _tools_requiring_host():
    global _needs_host
    if _needs_host is None:
        _needs_host = {t.name for t in await server.mcp.list_tools()
                       if 'host' in (t.parameters or {}).get('required', [])} - _NEVER
    return _needs_host


async def _call_tool(self, name, arguments=None, *args, **kwargs):
    arguments = dict(arguments or {})
    # ssh_conn_status without a host lists the connections (2.0.0); these tests were
    # written for its one-connection details
    if 'host' not in arguments and (name in await _tools_requiring_host() or name == 'ssh_conn_status'):
        labels = server.conns.labels()
        host = labels[0] if len(labels) == 1 else fallback_host
        if host is not None:
            arguments['host'] = host
    return await _original_call_tool(self, name, arguments, *args, **kwargs)


async def call_without_default(client, name, arguments=None):
    """Call a tool exactly as given (no `host` filled in)."""
    return await _original_call_tool(client, name, arguments or {})


def install():
    fastmcp.Client.call_tool = _call_tool


def the_client():
    """The SSH client of the one open connection (what tests used to read as
    mcp.ssh_client)."""
    connections = server.conns.all()
    return connections[0].client if connections else None


def use_connection(monkeypatch, fake, label='unit-host'):
    """Replace the open connections with one fake client (None: with none), for this test,
    and make it the current connection for code the test calls directly."""
    saved = server.conns.all()
    for connection in saved:
        server.conns.remove(connection)
    connection = server.conns.add(f'fake@{label}', fake, alias=label) if fake is not None else None
    token = server.conns.enter(connection)

    def restore():
        server.conns.leave(token)
        for c in server.conns.all():
            server.conns.remove(c)
        for c in saved:
            server.conns.add(c.key, c.client, c.alias)
    _cleanups(monkeypatch).append(restore)
    return connection


def _cleanups(monkeypatch):
    """monkeypatch has no generic finalizer; hang ours on a context it undoes."""
    holder = _CleanupHolder()
    monkeypatch.setattr(holder, 'active', True)   # undo() resets it -> __setattr__ runs cleanups
    return holder.cleanups


class _CleanupHolder:
    def __init__(self):
        object.__setattr__(self, 'cleanups', [])
        object.__setattr__(self, 'active', False)

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        if name == 'active' and value is False:
            for cleanup in self.cleanups:
                cleanup()
            self.cleanups.clear()



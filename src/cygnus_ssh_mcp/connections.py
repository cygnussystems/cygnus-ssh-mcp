"""The open SSH connections (2.0.0).

Up to 1.7 the server held one connection, in one variable that every tool read. Now
several stay open side by side and every call names its host. The tool bodies did not
have to change for that: a call's wrapper looks the host up here and makes its
connection the *current* one for that call only - a context variable, so it follows the
call into its worker thread and is invisible to every other call. Outside a call there
is no current connection, so no code can act on "whichever host happens to be open".
"""
import contextvars
import itertools
import threading
from collections import OrderedDict
from datetime import datetime, timezone

UTC = timezone.utc  # datetime.UTC is 3.11+; this package supports 3.10

_current = contextvars.ContextVar('ssh_mcp_current_connection', default=None)

# One counter for all connections, so a command's handle id says which command is meant
# without naming the host (each connection used to count from 1).
_command_ids = itertools.count(1)
_command_ids_lock = threading.Lock()


def next_command_id():
    with _command_ids_lock:
        return next(_command_ids)


class Connection:
    """One open connection, and what belongs to it alone: the lock that lets one
    operation at a time run on this host, and who holds it."""

    def __init__(self, key, client, alias=None):
        self.key = key              # 'user@host', as in the hosts file
        self.client = client
        self.alias = alias
        self.opened = datetime.now(UTC)
        self.lock = threading.Lock()
        self.foreground_op = None   # the _Operation holding `lock`, if any
        self.launched_pids = set()  # PIDs ssh_task_launch started on this host

    @property
    def label(self):
        """What a caller passes as `host`: the alias if there is one, else the key."""
        return self.alias or self.key

    def answers_to(self, name):
        return name in (self.key, self.alias)


class Connections:
    MAX_OPEN = 8

    def __init__(self):
        self._by_key = OrderedDict()
        self._lock = threading.RLock()
        self.lost = {}   # key -> why that host's last connection ended (shown on the next call)

    # --- the open set ---

    def add(self, key, client, alias=None):
        connection = Connection(key, client, alias)
        with self._lock:
            self._by_key[key] = connection
            self.lost.pop(key, None)
        return connection

    def get(self, key):
        with self._lock:
            return self._by_key.get(key)

    def find(self, name):
        """The open connection whose key or alias is `name`, else None."""
        with self._lock:
            for connection in self._by_key.values():
                if connection.answers_to(name):
                    return connection
        return None

    def for_client(self, client):
        with self._lock:
            for connection in self._by_key.values():
                if connection.client is client:
                    return connection
        return None

    def remove(self, connection, lost_because=None):
        """Take `connection` out of the open set (closing it is the caller's job)."""
        with self._lock:
            if self._by_key.get(connection.key) is connection:
                del self._by_key[connection.key]
            if lost_because:
                self.lost[connection.key] = lost_because
        if _current.get() is connection:
            _current.set(None)

    def all(self):
        with self._lock:
            return list(self._by_key.values())

    def __len__(self):
        with self._lock:
            return len(self._by_key)

    def labels(self):
        return [connection.label for connection in self.all()]

    # --- the current connection of the running call ---

    @property
    def current(self):
        connection = _current.get()
        if connection is not None and self.get(connection.key) is not connection:
            return None   # closed or lost since this call started
        return connection

    @property
    def client(self):
        """The current call's SSH client, or None. Every tool body reads this."""
        connection = self.current
        return connection.client if connection is not None else None

    def enter(self, connection):
        """Make `connection` current for the running call. Returns a token for leave()."""
        return _current.set(connection)

    def leave(self, token):
        try:
            _current.reset(token)
        except ValueError:
            _current.set(None)   # reset from another context (a worker thread): just clear


def run_in_context(func):
    """A thread target that runs `func` with the caller's context (threading.Thread does
    not copy it, unlike asyncio.to_thread) - so the current connection follows the call."""
    context = contextvars.copy_context()
    return lambda: context.run(func)

"""2.0.0: several connections open at once, and a required `host` on every remote tool.

The rule under test: a call acts on the host it names and on no other - never on
"whichever connection happens to be open". Driven with fake SSH clients; no host needed.
"""
import asyncio
import json
import threading
import time
from datetime import datetime, timezone

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

import host_default
from cygnus_ssh_mcp import connections, server
from cygnus_ssh_mcp.host_manager import SshHostManager
from cygnus_ssh_mcp.models import CommandHandle
from cygnus_ssh_mcp.ops.history import CommandHistoryManager

# Tools that take no `host`: they act on the hosts file, on a handle, or on the server.
NO_HOST = {'list_tools', 'ssh_host_list', 'ssh_host_use_config',
           'ssh_cmd_check_status', 'ssh_cmd_output', 'ssh_cmd_kill'}
# Tools where `host` is optional: omitted means all open connections.
OPTIONAL_HOST = {'ssh_conn_status', 'ssh_host_disconnect', 'ssh_cmd_history', 'ssh_cmd_clear_history'}


class FakeHost:
    """An SSH client that records what was run on it."""
    os_type = 'linux'
    sudo_password = None

    def __init__(self, name, delay=0, fail_with=None):
        self.name = name
        self.user = 'claude'
        self.host = f'{name}.example'
        self.delay = delay
        self.fail_with = fail_with
        self.alive = True
        self.closed = False
        self.commands = []
        self.history_manager = CommandHistoryManager(id_source=connections.next_command_id)

    def run(self, command, *args, **kwargs):
        self.commands.append(command)
        time.sleep(self.delay)
        if self.fail_with is not None:
            self.alive = False
            raise self.fail_with
        handle = self.history_manager.add_command(command, pid=100)
        handle.add_output(f"ran on {self.name}\n")
        handle.exit_code = 0
        handle.running = False
        handle.end_ts = datetime.now(timezone.utc)
        return handle

    def history(self):
        return self.history_manager.get_history()

    def output(self, handle_id, **kwargs):
        return self.history_manager.get_handle(handle_id).get_full_output()

    def probe_alive(self):
        return self.alive

    def get_connection_status(self, **kwargs):
        return {'cwd': '/home/claude', 'user': self.user, 'host': self.host, 'os_type': 'linux'}

    def close(self):
        self.closed = True
        self.alive = False


@pytest.fixture(autouse=True)
def no_leftover_operations(monkeypatch):
    """Operations that earlier tests in the same run handed off (a slow ssh_conn_connect on
    a real host, say) would show up in the merged history here."""
    monkeypatch.setattr(server, '_operations', type(server._operations)())


@pytest.fixture
def two_hosts(monkeypatch, tmp_path):
    """NUC and LENOVO open; nothing else configured."""
    monkeypatch.setattr(server, 'host_manager', SshHostManager(config_path=tmp_path / "hosts.toml"))
    host_default.use_connection(monkeypatch, None)        # start from no connections
    server.conns.leave(server.conns.enter(None))
    nuc, lenovo = FakeHost('nuc'), FakeHost('lenovo')
    server.conns.add('claude@nuc.example', nuc, alias='NUC')
    server.conns.add('claude@lenovo.example', lenovo, alias='LENOVO')
    return nuc, lenovo


async def call(tool, params):
    """Exactly as given: no `host` is filled in for these tests."""
    async with Client(server.mcp) as client:
        result = await host_default.call_without_default(client, tool, params)
    return json.loads(result.content[0].text)


async def error(tool, params):
    with pytest.raises(ToolError) as info:
        await call(tool, params)
    return str(info.value)


# --- which tools take a host -------------------------------------------------------------

@pytest.mark.asyncio
async def test_every_remote_tool_requires_host():
    async with Client(server.mcp) as client:
        tools = await client.list_tools()
    required = {t.name for t in tools if 'host' in t.inputSchema.get('required', [])}
    optional = {t.name for t in tools if 'host' in t.inputSchema['properties']} - required
    without = {t.name for t in tools} - required - optional
    assert without == NO_HOST, sorted(without ^ NO_HOST)
    assert optional == OPTIONAL_HOST, sorted(optional ^ OPTIONAL_HOST)
    assert len(required) == len(tools) - len(NO_HOST) - len(OPTIONAL_HOST)
    for name in ('ssh_cmd_run', 'ssh_file_write', 'ssh_dir_delete', 'ssh_task_kill', 'ssh_file_transfer'):
        assert name in required


# --- a call acts on the host it names ----------------------------------------------------

@pytest.mark.asyncio
async def test_a_call_lands_on_the_named_host_only(two_hosts):
    nuc, lenovo = two_hosts
    a = await call("ssh_cmd_run", {"host": "NUC", "command": "echo a"})
    b = await call("ssh_cmd_run", {"host": "LENOVO", "command": "echo b"})
    assert (nuc.commands, lenovo.commands) == (["echo a"], ["echo b"])
    assert a['output'] == "ran on nuc\n" and a['ran_on'] == 'NUC'
    assert b['output'] == "ran on lenovo\n" and b['ran_on'] == 'LENOVO'


@pytest.mark.asyncio
async def test_alias_and_key_name_the_same_connection(two_hosts):
    nuc, _ = two_hosts
    await call("ssh_cmd_run", {"host": "NUC", "command": "one"})
    await call("ssh_cmd_run", {"host": "claude@nuc.example", "command": "two"})
    await call("ssh_cmd_run", {"host": "nuc", "command": "three"})   # case, when unambiguous
    assert nuc.commands == ["one", "two", "three"]


@pytest.mark.asyncio
async def test_a_call_without_host_runs_nowhere(two_hosts):
    nuc, lenovo = two_hosts
    message = await error("ssh_cmd_run", {"command": "rm -rf /tmp/x"})
    assert "needs 'host'" in message and "host (required)" in message
    assert nuc.commands == [] and lenovo.commands == []


@pytest.mark.asyncio
async def test_an_unknown_or_unconnected_host_runs_nowhere(two_hosts, monkeypatch):
    nuc, lenovo = two_hosts
    message = await error("ssh_cmd_run", {"host": "HERMES", "command": "id"})
    assert "Unknown host 'HERMES'" in message and "NUC, LENOVO" in message
    server.host_manager.add_host(user="claude", host="hermes.example", password="p", port=22, alias="HERMES")
    message = await error("ssh_cmd_run", {"host": "HERMES", "command": "id"})
    assert "Not connected to HERMES" in message and "ssh_conn_connect(host='HERMES')" in message
    assert "nothing was run" in message
    assert nuc.commands == [] and lenovo.commands == []


def test_there_is_no_current_connection_between_calls(two_hosts):
    assert server.conns.client is None and server.conns.current is None


@pytest.mark.asyncio
async def test_a_call_does_not_inherit_another_calls_host(two_hosts):
    """Two calls at once: each sees only its own connection as current."""
    seen = {}

    def run_factory(host):
        original = host.run

        def run(command, *a, **k):
            time.sleep(0.15)
            seen[command] = server.conns.current.label
            return original(command, *a, **k)
        return run
    nuc, lenovo = two_hosts
    nuc.run, lenovo.run = run_factory(nuc), run_factory(lenovo)
    async with Client(server.mcp) as client:
        await asyncio.gather(*[
            host_default.call_without_default(client, "ssh_cmd_run", {"host": h, "command": f"{h}-{i}"})
            for i in range(2) for h in ("NUC", "LENOVO") if not (i == 1)])
    assert seen == {"NUC-0": "NUC", "LENOVO-0": "LENOVO"}


# --- one operation at a time PER HOST ----------------------------------------------------

@pytest.mark.asyncio
async def test_a_busy_host_does_not_block_another_host(two_hosts):
    nuc, lenovo = two_hosts
    nuc.delay = 0.6
    async with Client(server.mcp) as client:
        slow = asyncio.create_task(host_default.call_without_default(
            client, "ssh_cmd_run", {"host": "NUC", "command": "slow"}))
        await asyncio.sleep(0.2)
        started = time.time()
        other = json.loads((await host_default.call_without_default(
            client, "ssh_cmd_run", {"host": "LENOVO", "command": "quick"})).content[0].text)
        same = json.loads((await host_default.call_without_default(
            client, "ssh_cmd_run", {"host": "NUC", "command": "second"})).content[0].text)
        assert time.time() - started < 0.35, "the other host waited for the busy one"
        assert other['status'] == 'success' and other['ran_on'] == 'LENOVO'
        assert same['status'] == 'busy' and "on NUC" in same['error'] and "other hosts" in same['error']
        assert json.loads((await slow).content[0].text)['status'] == 'success'
    assert nuc.commands == ["slow"] and lenovo.commands == ["quick"]


# --- losing one connection ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_lost_connection_leaves_the_others_open(two_hosts):
    nuc, lenovo = two_hosts
    nuc.fail_with = ConnectionResetError("[WinError 10054] reset")
    lost = await call("ssh_cmd_run", {"host": "NUC", "command": "x"})
    text = json.dumps(lost)
    assert "CONNECTION_LOST" in text and "ssh_conn_connect(host='NUC')" in text
    assert nuc.closed and server.conns.labels() == ['LENOVO']
    ok = await call("ssh_cmd_run", {"host": "LENOVO", "command": "still here"})
    assert ok['status'] == 'success'
    assert not lenovo.closed


# --- handles and history -----------------------------------------------------------------

def test_command_ids_are_unique_across_connections():
    a = CommandHistoryManager(id_source=connections.next_command_id)
    b = CommandHistoryManager(id_source=connections.next_command_id)
    ids = [m.add_command("x").id for m in (a, b, a, b)]
    assert len(set(ids)) == 4 and ids == sorted(ids)
    # without a shared source a manager still counts on its own (the client's unit tests)
    assert CommandHistoryManager().add_command("x").id == 1


@pytest.mark.asyncio
async def test_a_handle_finds_its_host_without_being_told(two_hosts):
    a = await call("ssh_cmd_run", {"host": "NUC", "command": "on nuc"})
    b = await call("ssh_cmd_run", {"host": "LENOVO", "command": "on lenovo"})
    assert a['handle_id'] != b['handle_id']
    for response, label in ((a, 'NUC'), (b, 'LENOVO')):
        status = await call("ssh_cmd_check_status", {"handle_id": response["handle_id"], "wait_seconds": 0.1})
        assert status['ran_on'] == label, status


@pytest.mark.asyncio
async def test_history_is_per_host_or_merged(two_hosts):
    await call("ssh_cmd_run", {"host": "NUC", "command": "first"})
    await call("ssh_cmd_run", {"host": "LENOVO", "command": "second"})
    await call("ssh_cmd_run", {"host": "NUC", "command": "third"})
    merged = await call_list("ssh_cmd_history", {})
    assert [(e['host'], e['command']) for e in merged] == [('NUC', 'first'), ('LENOVO', 'second'), ('NUC', 'third')]
    only = await call_list("ssh_cmd_history", {"host": "LENOVO"})
    assert [(e['host'], e['command']) for e in only] == [('LENOVO', 'second')]
    cleared = await call("ssh_cmd_clear_history", {"host": "NUC"})
    assert cleared['cleared_entries'] == 2
    assert [e['command'] for e in await call_list("ssh_cmd_history", {})] == ['second']


async def call_list(tool, params):
    async with Client(server.mcp) as client:
        result = await host_default.call_without_default(client, tool, params)
    data = result.data if getattr(result, 'data', None) is not None else json.loads(result.content[0].text)
    return data if isinstance(data, list) else data.get('result', data)


# --- status, disconnect, the cap ---------------------------------------------------------

@pytest.mark.asyncio
async def test_status_lists_the_open_connections(two_hosts):
    status = await call("ssh_conn_status", {})
    assert status['count'] == 2
    assert [(c['host'], c['key'], c['busy']) for c in status['connections']] == [
        ('NUC', 'claude@nuc.example', None), ('LENOVO', 'claude@lenovo.example', None)]
    one = await call("ssh_conn_status", {"host": "LENOVO"})
    assert one['connected'] is True and one['ran_on'] == 'LENOVO'


@pytest.mark.asyncio
async def test_disconnect_one_then_all(two_hosts):
    nuc, lenovo = two_hosts
    one = await call("ssh_host_disconnect", {"host": "NUC"})
    assert one['disconnected_from'] == ['NUC'] and one['still_open'] == ['LENOVO']
    assert nuc.closed and not lenovo.closed
    again = await call("ssh_host_disconnect", {"host": "NUC"})
    assert again['status'] == 'error' or again['was_connected'] is False
    rest = await call("ssh_host_disconnect", {})
    assert rest['disconnected_from'] == ['LENOVO'] and rest['still_open'] == []
    assert lenovo.closed and len(server.conns) == 0
    assert (await call("ssh_host_disconnect", {}))['was_connected'] is False


@pytest.mark.asyncio
async def test_is_connected_is_per_host(two_hosts):
    nuc, _ = two_hosts
    async with Client(server.mcp) as client:
        async def connected(host):
            return (await host_default.call_without_default(client, "ssh_conn_is_connected", {"host": host})).data
        assert await connected("NUC") is True and await connected("HERMES") is False
        nuc.alive = False
        assert await connected("NUC") is False        # found dead: dropped
        assert await connected("LENOVO") is True
    assert server.conns.labels() == ['LENOVO']


@pytest.mark.asyncio
async def test_connect_keeps_other_connections_and_reports_what_to_pass(two_hosts, monkeypatch):
    server.host_manager.add_host(user="claude", host="hermes.example", password="p", port=22, alias="HERMES")
    hermes = FakeHost('hermes')
    hermes.full_status = lambda **k: {}
    hermes.update_connection_status = lambda **k: None
    hermes.capabilities = {}
    made = []

    def make(**kwargs):
        made.append(kwargs)
        return hermes
    monkeypatch.setattr(server, 'SshClient', make)
    result = await call("ssh_conn_connect", {"host": "HERMES"})
    assert result['status'] == 'success' and result['use_as_host'] == 'HERMES'
    assert result['already_connected'] is False
    assert result['open_connections'] == ['NUC', 'LENOVO', 'HERMES']
    assert made[0]['command_id_source'] is connections.next_command_id
    # connecting again does not reconnect
    again = await call("ssh_conn_connect", {"host": "claude@hermes.example"})
    assert again['already_connected'] is True and len(made) == 1
    # host_name, the 1.x name, is still understood
    assert (await call("ssh_conn_connect", {"host_name": "HERMES"}))['already_connected'] is True


@pytest.mark.asyncio
async def test_the_connection_cap(two_hosts, monkeypatch):
    for i in range(server.conns.MAX_OPEN - 2):
        server.conns.add(f'u@h{i}', FakeHost(f'h{i}'), alias=f'H{i}')
    server.host_manager.add_host(user="claude", host="hermes.example", password="p", port=22, alias="HERMES")
    monkeypatch.setattr(server, 'SshClient', lambda **k: pytest.fail("connected past the cap"))
    message = await error("ssh_conn_connect", {"host": "HERMES"})
    assert "is the limit" in message and "ssh_host_disconnect" in message


def test_worker_threads_start_without_a_current_connection(two_hosts):
    """A new thread must not see a connection it was not given."""
    server.conns.enter(server.conns.find('NUC'))
    seen = []
    thread = threading.Thread(target=server._fresh_context(lambda: seen.append(server.conns.current)))
    thread.start()
    thread.join()
    assert seen == [None]


# --- found by the docs review (2026-12-21) ---

@pytest.fixture
def nothing_open(monkeypatch, tmp_path):
    monkeypatch.setattr(server, 'host_manager', SshHostManager(config_path=tmp_path / "hosts.toml"))
    host_default.use_connection(monkeypatch, None)
    return server.host_manager


@pytest.mark.asyncio
async def test_a_call_without_host_is_told_what_is_open(two_hosts):
    text = await error('ssh_cmd_run', {'command': 'id'})
    assert "needs 'host'" in text and 'NUC' in text and 'LENOVO' in text
    assert 'ssh_conn_connect' in text
    assert two_hosts[0].commands == [] and two_hosts[1].commands == []


@pytest.mark.asyncio
async def test_missing_host_on_add_host_gets_no_connection_hint(two_hosts):
    text = await error('ssh_conn_add_host', {'user': 'u', 'password': 'S3cret!'})
    assert "needs 'host'" in text and 'Open connections' not in text and 'S3cret' not in text


@pytest.mark.asyncio
async def test_history_with_nothing_connected_is_not_an_error(nothing_open):
    assert len(server.conns) == 0
    async with Client(server.mcp) as client:
        await host_default.call_without_default(client, 'ssh_cmd_history', {})
    assert (await call('ssh_cmd_clear_history', {}))['status'] == 'success'


@pytest.mark.asyncio
async def test_host_remove_accepts_an_alias(nothing_open):
    nothing_open.add_host(user='u', host='h.example', port=22, password='pw', alias='box')
    assert (await call('ssh_host_remove', {'host': 'box'}))['status'] == 'success'
    assert nothing_open.hosts == {}
    assert (await call('ssh_host_remove', {'host': 'box'}))['status'] == 'error'


@pytest.mark.asyncio
async def test_check_status_with_a_pid_points_to_task_status(two_hosts):
    result = await call('ssh_cmd_check_status', {'handle_id': 4242, 'wait_seconds': 0.1})
    assert result['status'] == 'not_found' and 'ssh_task_status' in result['error']
    assert 'is_background_task' not in result


# --- from the tester's 2.0.0 round (2026-12-21) ---

class TaskHost(FakeHost):
    """A FakeHost with background tasks: knows only the PIDs launched on it."""
    alias = None
    def __init__(self, name, first_pid):
        super().__init__(name)
        self.next_pid = first_pid
        self.tasks, self.killed, self.puts, self.gets = set(), [], [], []

    def launch(self, command, *args, **kwargs):
        handle = CommandHandle(1, command)
        handle.pid = self.next_pid
        handle.start_ts = datetime.now(timezone.utc)
        handle.stdout_log = handle.stderr_log = None
        self.tasks.add(handle.pid)
        self.next_pid += 1
        return handle

    def task_status(self, pid):
        return 'running' if pid in self.tasks else 'exited'

    def task_kill(self, pid, *args):
        self.killed.append(pid)
        return ('killed' if pid in self.tasks else 'already_exited'), False

    def put(self, local, remote):
        self.puts.append((local, remote))
        if '/missing/' in remote:
            raise IOError(2, 'No such file')

    def get(self, remote, local):
        self.gets.append((remote, local))
        if 'nofile' in remote:
            raise IOError(2, 'No such file')
        with open(local, 'wb') as f:
            f.write(b'data\n')


@pytest.fixture
def task_hosts(monkeypatch, tmp_path):
    monkeypatch.setattr(server, 'host_manager', SshHostManager(config_path=tmp_path / "hosts.toml"))
    host_default.use_connection(monkeypatch, None)
    a, b = TaskHost('a', 5000), TaskHost('b', 9000)
    server.conns.add('claude@a.example', a, alias='A')
    server.conns.add('claude@b.example', b, alias='B')
    return a, b


@pytest.mark.asyncio
async def test_a_pid_from_another_host_is_called_out(task_hosts):
    a, b = task_hosts
    pid = (await call('ssh_task_launch', {'host': 'A', 'command': 'sleep 60'}))['pid']
    right = await call('ssh_task_status', {'host': 'A', 'pid': pid})
    assert right['status'] == 'running' and 'warning' not in right
    wrong = await call('ssh_task_status', {'host': 'B', 'pid': pid})
    assert "launched with ssh_task_launch on A" in wrong['warning']
    assert f"ssh_task_status(host='A', pid={pid})" in wrong['warning']


@pytest.mark.asyncio
async def test_kill_refuses_a_pid_launched_on_another_host(task_hosts):
    a, b = task_hosts
    pid = (await call('ssh_task_launch', {'host': 'A', 'command': 'sleep 60'}))['pid']
    text = await error('ssh_task_kill', {'host': 'B', 'pid': pid})
    assert 'Nothing was killed' in text and "host='A'" in text
    assert b.killed == [] and a.killed == []
    assert (await call('ssh_task_kill', {'host': 'A', 'pid': pid}))['result'] == 'killed'
    # a PID this server launched nowhere is still accepted (any real remote PID)
    assert (await call('ssh_task_kill', {'host': 'B', 'pid': 77}))['result'] == 'already_exited'


def _manager(tmp_path, **hosts):
    manager = SshHostManager(config_path=tmp_path / "hosts.toml")
    for alias, (user, host) in hosts.items():
        manager.add_host(user=user, host=host, port=22, password='pw', alias=alias)
    return manager


def test_configured_hosts_match_ignoring_case_and_spaces(tmp_path):
    manager = _manager(tmp_path, **{'alpine-test': ('claude', '192.168.1.38')})
    for name in ('alpine-test', 'ALPINE-TEST', ' Alpine-Test ', 'CLAUDE@192.168.1.38'):
        assert manager.resolve_host(name)[0] == 'claude@192.168.1.38'


def test_two_aliases_differing_only_in_case_are_not_guessed(tmp_path):
    manager = _manager(tmp_path, Web=('u', 'a.example'), web=('u', 'b.example'))
    assert manager.resolve_host('web')[0] == 'u@b.example'       # exact still works
    with pytest.raises(Exception) as info:
        manager.resolve_host('WEB')
    assert 'more than one' in str(info.value)


def test_unknown_host_gets_suggestions_but_an_address_is_not_accepted(tmp_path):
    manager = _manager(tmp_path, **{'alpine-test': ('claude', '192.168.1.38')})
    with pytest.raises(Exception) as info:
        manager.resolve_host('192.168.1.38')
    assert 'Did you mean alpine-test (claude@192.168.1.38)?' in str(info.value)
    with pytest.raises(Exception) as info:
        manager.resolve_host('alpine-tst')
    assert 'alpine-test' in str(info.value)
    with pytest.raises(Exception) as info:
        manager.resolve_host('zzz')
    assert 'Did you mean' not in str(info.value) and 'pw' not in str(info.value)


@pytest.mark.asyncio
async def test_unknown_host_on_a_tool_call_suggests_the_configured_one(two_hosts):
    server.host_manager.add_host(user='claude', host='192.168.1.38', port=22, password='pw', alias='alpine-test')
    text = await error('ssh_cmd_run', {'host': 'alpine-tst', 'command': 'id'})
    assert 'Unknown host' in text and 'Did you mean alpine-test' in text and 'Nothing was run' in text
    text = await error('ssh_cmd_run', {'host': 'ALPINE-TEST', 'command': 'id'})
    assert 'Not connected to' in text      # configured, so not "unknown"


@pytest.mark.asyncio
async def test_transfer_errors_say_which_side(task_hosts, tmp_path):
    a, _ = task_hosts
    text = await error('ssh_file_transfer', {'host': 'A', 'direction': 'download',
                                             'remote_path': '/etc/motd', 'local_path': str(tmp_path / 'dl' / 'motd')})
    assert 'local folder' in text and 'create_dirs=True' in text and a.gets == []
    text = await error('ssh_file_transfer', {'host': 'A', 'direction': 'upload',
                                             'remote_path': '/tmp/x', 'local_path': str(tmp_path / 'nope.txt')})
    assert 'local file' in text and a.puts == []
    source = tmp_path / 'f.txt'
    source.write_bytes(b'x\n')
    text = await error('ssh_file_transfer', {'host': 'A', 'direction': 'upload',
                                             'remote_path': '/missing/f.txt', 'local_path': str(source)})
    assert 'remote folder /missing' in text and ' on A' in text and 'ssh_dir_mkdir' in text
    text = await error('ssh_file_transfer', {'host': 'A', 'direction': 'download',
                                             'remote_path': '/tmp/nofile', 'local_path': str(tmp_path / 'out')})
    assert 'remote file /tmp/nofile does not exist on A' in text


@pytest.mark.asyncio
async def test_transfer_create_dirs(task_hosts, tmp_path):
    a, _ = task_hosts
    target = tmp_path / 'new' / 'deep' / 'motd'
    result = await call('ssh_file_transfer', {'host': 'A', 'direction': 'download', 'create_dirs': True,
                                              'remote_path': '/etc/motd', 'local_path': str(target)})
    assert result['success'] and target.read_bytes() == b'data\n'
    source = tmp_path / 'f.txt'
    source.write_bytes(b'x\n')
    await call('ssh_file_transfer', {'host': 'A', 'direction': 'upload', 'create_dirs': True,
                                     'remote_path': '/srv/new dir/f.txt', 'local_path': str(source)})
    assert a.commands == ["mkdir -p '/srv/new dir'"]


@pytest.mark.asyncio
async def test_listed_values_match_ignoring_case(task_hosts, tmp_path):
    source = tmp_path / 'f.txt'
    source.write_bytes(b'a\r\nb\r\n')
    result = await call('ssh_file_transfer', {'host': 'A', 'direction': 'UPLOAD', 'line_endings': 'LF',
                                              'remote_path': '/tmp/f.txt', 'local_path': str(source)})
    assert result['line_endings'] == 'lf' and result['line_endings_converted'] == 2
    text = await error('ssh_file_transfer', {'host': 'A', 'direction': 'upload', 'line_endings': 'unix',
                                             'remote_path': '/tmp/f.txt', 'local_path': str(source)})
    assert 'lf' in text

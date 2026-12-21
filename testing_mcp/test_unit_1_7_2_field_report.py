"""The four things a five-week field report (an admin project, 440 calls) showed in 1.7.1:

- a connect that failed was reported as the loss of the PREVIOUS host's connection;
- a hosts-file value that was not a key path was handed to open() and echoed in the error;
- parameter names a model guesses (`timeout`, `host_alias`, `username`, `key_path`) got
  pydantic's "Unexpected keyword argument", which names neither the right parameter nor
  the valid ones, and whose "missing argument" line repeats the arguments sent;
- text files uploaded from Windows arrived with CRLF, with no option and no warning.

No host is needed: the server tools are driven with fake SSH clients.
"""
import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from cygnus_ssh_mcp import line_endings, server
from cygnus_ssh_mcp.host_manager import SshHostManager
from cygnus_ssh_mcp.models import SshError
from cygnus_ssh_mcp.param_names import resolve_arguments

NOT_A_PATH = "pw?Secret*9"   # what a password in the keyfile field looks like
# What a connect to an unreachable host fails with on Windows. The server takes this text
# for a lost connection when it comes from a command - which is how a failed connect came
# to be reported as "the connection to <previous host> is gone".
CONNECT_TIMEOUT = "Connection failed: [WinError 10060] A connection attempt failed"


async def _call(tool, params):
    async with Client(server.mcp) as client:
        result = await client.call_tool(tool, params)
    return json.loads(result.content[0].text)


async def _error(tool, params):
    with pytest.raises(ToolError) as info:
        await _call(tool, params)
    return str(info.value)


@pytest.fixture
def hosts(monkeypatch, tmp_path):
    manager = SshHostManager(config_path=tmp_path / "hosts.toml")
    monkeypatch.setattr(server, 'host_manager', manager)
    monkeypatch.setattr(server.mcp, 'ssh_client', None, raising=False)
    return manager


class _OpenConnection:
    """A connection that is open when another connect is attempted."""
    alias = 'NUC'
    user = 'claude'
    host = '192.0.2.6'
    os_type = 'linux'
    closed = False

    def close(self):
        self.closed = True

    def probe_alive(self):
        return not self.closed

    def put(self, local, remote):
        with open(local, 'rb') as f:
            self.uploaded = f.read()

    def get(self, remote, local):
        with open(local, 'wb') as f:
            f.write(self.remote_bytes)

    def get_connection_status(self):
        return {'cwd': '/home/claude'}


# --- a failed connect -------------------------------------------------------------------

@pytest.mark.asyncio
async def test_failed_connect_does_not_blame_the_previous_host(monkeypatch, hosts):
    hosts.add_host(user="claude", host="192.0.2.30", password="p", port=22, alias="HERMES")
    old = _OpenConnection()
    monkeypatch.setattr(server.mcp, 'ssh_client', old, raising=False)

    def refuse(**kwargs):
        raise SshError(CONNECT_TIMEOUT)
    monkeypatch.setattr(server, 'SshClient', refuse)

    message = await _error("ssh_conn_connect", {"host_name": "HERMES"})
    assert "CONNECTION_LOST" not in message, message
    assert "Reconnect with ssh_conn_connect(host_name='NUC')" not in message
    assert "HERMES" in message and "10060" in message
    # ...and it says what happened to the connection that was open
    assert "NUC" in message and "no connection is open now" in message
    assert old.closed and server.mcp.ssh_client is None


@pytest.mark.asyncio
async def test_failed_connect_with_nothing_open_is_not_a_lost_connection(monkeypatch, hosts):
    hosts.add_host(user="claude", host="192.0.2.30", password="p", port=22, alias="HERMES")

    def refuse(**kwargs):
        raise SshError(CONNECT_TIMEOUT)
    monkeypatch.setattr(server, 'SshClient', refuse)

    message = await _error("ssh_conn_connect", {"host_name": "HERMES"})
    assert "CONNECTION_LOST" not in message and "to the host" not in message, message
    assert "10060" in message


# --- a keyfile setting that is not a file ------------------------------------------------

@pytest.mark.asyncio
async def test_connect_never_echoes_a_keyfile_setting_that_is_not_a_file(monkeypatch, hosts):
    # Written to the hosts file by hand: a password in the keyfile field
    hosts.add_host(user="claude", host="192.0.2.40", port=22, keyfile=NOT_A_PATH, alias="CAPRARA")
    old = _OpenConnection()
    monkeypatch.setattr(server.mcp, 'ssh_client', old, raising=False)

    def must_not_be_reached(**kwargs):
        raise AssertionError("connect was attempted with a keyfile that is not a file")
    monkeypatch.setattr(server, 'SshClient', must_not_be_reached)

    message = await _error("ssh_conn_connect", {"host_name": "CAPRARA"})
    assert NOT_A_PATH not in message, message
    assert "keyfile" in message and "ssh_host_update" in message
    # the open connection is untouched: nothing was attempted
    assert not old.closed and server.mcp.ssh_client is old


@pytest.mark.asyncio
async def test_add_host_refuses_a_keyfile_that_does_not_exist(hosts, tmp_path):
    data = await _call("ssh_conn_add_host", {"user": "u", "host": "h.example", "keyfile": str(tmp_path / "missing")})
    assert data['status'] == 'error' and "keyfile" in data['error'], data
    assert hosts.get_host("u@h.example") is None


@pytest.mark.asyncio
async def test_add_and_update_accept_a_keyfile_that_exists(hosts, tmp_path):
    key = tmp_path / "id_test"
    key.write_text("not a real key, but a file")
    data = await _call("ssh_conn_add_host", {"user": "u", "host": "h.example", "keyfile": str(key)})
    assert data['status'] == 'success', data
    data = await _call("ssh_host_update", {"host_name": "u@h.example", "keyfile": str(tmp_path / "missing")})
    assert data['status'] == 'error' and "keyfile" in data['error'], data
    assert hosts.get_host("u@h.example")['keyfile'] == str(key)


# --- parameter names ---------------------------------------------------------------------

CMD_RUN = ({'command': {}, 'io_timeout': {}, 'runtime_timeout': {}, 'use_sudo': {}, 'cwd': {}, 'wait_timeout': {}},
           ['command'])
ADD_HOST = ({'user': {}, 'host': {}, 'password': {}, 'port': {}, 'alias': {}, 'keyfile': {}, 'key_passphrase': {}},
            ['user', 'host'])


def test_correct_arguments_pass_through_untouched():
    args = {'command': 'ls', 'use_sudo': True}
    resolved, renames = resolve_arguments('ssh_cmd_run', args, *CMD_RUN)
    assert resolved is args and renames == []


@pytest.mark.parametrize("tool, schema, given, expected", [
    ('ssh_conn_connect', ({'host_name': {}}, ['host_name']), {'host_alias': 'NUC'}, {'host_name': 'NUC'}),
    ('ssh_conn_connect', ({'host_name': {}}, ['host_name']), {'host': 'NUC'}, {'host_name': 'NUC'}),
    ('ssh_conn_add_host', ADD_HOST, {'username': 'u', 'hostname': 'h', 'key_path': 'k'},
     {'user': 'u', 'host': 'h', 'keyfile': 'k'}),
    ('ssh_conn_add_host', ADD_HOST, {'user': 'u', 'host': 'h', 'passphrase': 's', 'host_alias': 'a'},
     {'user': 'u', 'host': 'h', 'key_passphrase': 's', 'alias': 'a'}),
    ('ssh_cmd_run', CMD_RUN, {'cmd': 'ls', 'sudo': True}, {'command': 'ls', 'use_sudo': True}),
    ('ssh_cmd_run', CMD_RUN, {'command': 'ls', 'description': 'list files'}, {'command': 'ls'}),
    ('ssh_file_stat', ({'path': {}}, ['path']), {'file_path': '/etc/hosts'}, {'path': '/etc/hosts'}),
    ('ssh_file_move', ({'source': {}, 'destination': {}}, ['source', 'destination']),
     {'source_path': '/a', 'destination_path': '/b'}, {'source': '/a', 'destination': '/b'}),
])
def test_guessed_names_are_taken_as_the_parameter_they_mean(tool, schema, given, expected):
    resolved, renames = resolve_arguments(tool, given, *schema)
    assert resolved == expected
    assert all(used in schema[0] for _given, used in renames)


def test_timeout_on_cmd_run_is_explained_not_guessed():
    with pytest.raises(ToolError) as info:
        resolve_arguments('ssh_cmd_run', {'command': 'ls', 'timeout': 30}, *CMD_RUN)
    message = str(info.value)
    for name in ('io_timeout', 'wait_timeout', 'runtime_timeout'):
        assert name in message


def test_unknown_name_lists_the_real_parameters_and_suggests_one():
    with pytest.raises(ToolError) as info:
        resolve_arguments('ssh_cmd_run', {'command': 'ls', 'io_timout': 5}, *CMD_RUN)
    message = str(info.value)
    assert "no parameter 'io_timout'" in message and "'io_timeout'" in message
    assert "command (required)" in message and "wait_timeout" in message


def test_the_same_parameter_given_twice_is_refused():
    with pytest.raises(ToolError) as info:
        resolve_arguments('ssh_cmd_run', {'command': 'ls', 'cmd': 'rm -rf /'}, *CMD_RUN)
    assert "pass only 'command'" in str(info.value)


def test_a_local_or_remote_path_is_never_guessed():
    schema = ({'direction': {}, 'local_path': {}, 'remote_path': {}}, ['direction', 'local_path', 'remote_path'])
    with pytest.raises(ToolError):
        resolve_arguments('ssh_file_transfer', {'direction': 'upload', 'path': '/x', 'remote_path': '/y'}, *schema)


@pytest.mark.asyncio
async def test_a_wrong_call_never_repeats_the_values_that_were_sent(hosts):
    message = await _error("ssh_conn_add_host", {"usernme": "u", "password": "hunter2-SECRET", "bogus": "x"})
    assert "hunter2-SECRET" not in message, message
    assert "needs 'user', 'host'" in message and "no parameter 'bogus'" in message


@pytest.mark.asyncio
async def test_guessed_names_work_through_the_server(hosts):
    message = await _error("ssh_conn_connect", {"host_alias": "nope"})
    assert "Host 'nope' not found" in message          # reached the tool as host_name
    async with Client(server.mcp) as client:
        schema = next(t for t in await client.list_tools() if t.name == "ssh_conn_connect").inputSchema
    assert list(schema['properties']) == ['host_name']  # accepted, not advertised


# --- line endings ------------------------------------------------------------------------

def test_sniff(tmp_path):
    cases = {'crlf': b"a\r\nb\r\n", 'lf': b"a\nb\n", 'mixed': b"a\r\nb\n", 'none': b"abc",
             'binary': b"\x7fELF\0\0\r\n", }
    for expected, data in cases.items():
        f = tmp_path / expected
        f.write_bytes(data)
        assert line_endings.sniff(str(f)) == expected


def test_convert_file_both_ways(tmp_path):
    src, dst = tmp_path / "s", tmp_path / "d"
    src.write_bytes(b"a\r\nb\nc\r\n")
    assert line_endings.convert_file(str(src), str(dst), 'lf') == 2
    assert dst.read_bytes() == b"a\nb\nc\n"
    assert line_endings.convert_file(str(src), str(dst), 'crlf') == 1
    assert dst.read_bytes() == b"a\r\nb\r\nc\r\n"
    assert src.read_bytes() == b"a\r\nb\nc\r\n"   # the source is never changed


@pytest.fixture
def connection(monkeypatch):
    conn = _OpenConnection()
    monkeypatch.setattr(server.mcp, 'ssh_client', conn, raising=False)
    return conn


@pytest.mark.asyncio
async def test_upload_converts_to_lf_when_asked_and_leaves_the_local_file(connection, tmp_path):
    script = tmp_path / "run.sh"
    script.write_bytes(b"#!/bin/sh\r\necho hi\r\n")
    data = await _call("ssh_file_transfer", {"direction": "upload", "local_path": str(script),
                                             "remote_path": "/tmp/run.sh", "line_endings": "lf"})
    assert connection.uploaded == b"#!/bin/sh\necho hi\n"
    assert data['line_endings'] == 'lf' and data['line_endings_converted'] == 2
    assert 'warning' not in data
    assert script.read_bytes() == b"#!/bin/sh\r\necho hi\r\n"


@pytest.mark.asyncio
async def test_upload_of_crlf_text_to_linux_warns_and_changes_nothing(connection, tmp_path):
    script = tmp_path / "run.sh"
    script.write_bytes(b"#!/bin/sh\r\necho hi\r\n")
    data = await _call("ssh_file_transfer", {"direction": "upload", "local_path": str(script),
                                             "remote_path": "/tmp/run.sh"})
    assert connection.uploaded == b"#!/bin/sh\r\necho hi\r\n"
    assert "line_endings='lf'" in data['warning']


@pytest.mark.asyncio
async def test_no_warning_for_lf_text_binary_or_a_windows_host(connection, tmp_path, monkeypatch):
    lf, binary, crlf = tmp_path / "a.sh", tmp_path / "a.bin", tmp_path / "a.txt"
    lf.write_bytes(b"echo hi\n")
    binary.write_bytes(b"\0\1\2\r\n")
    crlf.write_bytes(b"a\r\n")
    for path in (lf, binary):
        data = await _call("ssh_file_transfer", {"direction": "upload", "local_path": str(path), "remote_path": "/tmp/x"})
        assert 'warning' not in data, data
    monkeypatch.setattr(connection, 'os_type', 'windows', raising=False)
    data = await _call("ssh_file_transfer", {"direction": "upload", "local_path": str(crlf), "remote_path": "C:\\x"})
    assert 'warning' not in data, data


@pytest.mark.asyncio
async def test_a_binary_file_is_not_converted(connection, tmp_path):
    binary = tmp_path / "a.bin"
    binary.write_bytes(b"\0\1\2\r\n")
    data = await _call("ssh_file_transfer", {"direction": "upload", "local_path": str(binary),
                                             "remote_path": "/tmp/a.bin", "line_endings": "lf"})
    assert connection.uploaded == b"\0\1\2\r\n"
    assert "binary" in data['line_endings_note'] and 'line_endings_converted' not in data


@pytest.mark.asyncio
async def test_download_converts_the_local_copy(connection, tmp_path):
    connection.remote_bytes = b"a\nb\n"
    target = tmp_path / "got.txt"
    data = await _call("ssh_file_transfer", {"direction": "download", "local_path": str(target),
                                             "remote_path": "/etc/x", "line_endings": "crlf"})
    assert target.read_bytes() == b"a\r\nb\r\n"
    assert data['line_endings_converted'] == 2


@pytest.mark.asyncio
async def test_dir_upload_reports_crlf_text_files(connection, tmp_path, monkeypatch):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.sh").write_bytes(b"echo\r\n")
    (tmp_path / "sub" / "b.conf").write_bytes(b"x=1\r\n")
    (tmp_path / "c.sh").write_bytes(b"echo\n")
    (tmp_path / "d.bin").write_bytes(b"\0\r\n")
    monkeypatch.setattr(connection, 'transfer_directory', lambda **k: {'success': True}, raising=False)
    data = await _call("ssh_dir_transfer", {"direction": "upload", "local_path": str(tmp_path), "remote_path": "/srv/x"})
    assert data['crlf_text_files'] == 2
    assert "a.sh" in data['warning'] and "sub/b.conf" in data['warning']

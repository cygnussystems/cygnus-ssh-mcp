"""What the tools promise in their descriptions, checked against what they return.

Every bug the LLM tester found in 1.7.0/1.7.1 was of one kind: the code did something
reasonable, but not what the tool's own description (or its error text) said - a field
with another name, a documented status that could never be returned, advice that could
not work. The integration suites checked behaviour on real hosts, not these promises.
These tests drive the server tools with a fake SSH client, so they need no host.
"""
import json
import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastmcp import Client

import host_default

from cygnus_ssh_mcp import server
from cygnus_ssh_mcp.client import SshClient
from cygnus_ssh_mcp.models import CommandFailed, CommandHandle, SudoRequired
from cygnus_ssh_mcp.ops.run import SshRunOperations_Linux


def _handle(exit_code, stdout=("out-line",), stderr=("err-line",)):
    h = CommandHandle(7, "the command", pid=4321)
    for line in stdout:
        h.add_output(line + "\n")
    for line in stderr:
        h.add_stderr_output(line + "\n")
    h.exit_code = exit_code
    h.running = False
    h.end_ts = datetime.now(timezone.utc)
    return h


class _FakeClient:
    """Just enough of SshClient for ssh_cmd_run, ssh_task_status and ssh_conn_verify_sudo."""
    os_type = 'linux'
    sudo_password = None
    user = 'root'

    def __init__(self, run=None, task_states=None, capabilities=None):
        self._run = run
        self._task_states = list(task_states or [])
        self.task_status_calls = 0
        self.capabilities = capabilities if capabilities is not None else {}
        self.run_ops = SshRunOperations_Linux(self)
        self.task_ops = None

    def run(self, *args, **kwargs):
        return self._run(*args, **kwargs)

    def task_status(self, pid):
        self.task_status_calls += 1
        return self._task_states.pop(0) if len(self._task_states) > 1 else self._task_states[0]


async def _call(monkeypatch, fake, tool, params):
    host_default.use_connection(monkeypatch, fake)
    async with Client(server.mcp) as client:
        result = await client.call_tool(tool, params)
    return json.loads(result.content[0].text)


async def _tool(name):
    async with Client(server.mcp) as client:
        return next(t for t in await client.list_tools() if t.name == name)


# --- ssh_cmd_run: a failed command has the same fields as a successful one -----------------

# What both responses must carry. `output`, not `stdout`: up to 1.7.0 command_failed used
# `stdout` and had no pid or times, against its own description.
_COMPLETED_FIELDS = {'status', 'id', 'handle_id', 'command', 'exit_code', 'output', 'stderr',
                     'output_truncated', 'stderr_truncated', 'pid', 'cwd', 'start_time', 'end_time'}


@pytest.mark.asyncio
async def test_cmd_run_success_fields(monkeypatch):
    fake = _FakeClient(run=lambda *a, **k: _handle(0))
    data = await _call(monkeypatch, fake, "ssh_cmd_run", {"command": "true"})
    assert data['status'] == 'success'
    assert _COMPLETED_FIELDS <= set(data), sorted(_COMPLETED_FIELDS - set(data))
    assert data['output'] == "out-line\n" and data['stderr'] == "err-line\n"


@pytest.mark.asyncio
async def test_cmd_run_command_failed_has_the_same_fields_as_success(monkeypatch):
    def run(*a, **k):
        e = CommandFailed(3, "out-line\n", "err-line\n")
        e.handle = _handle(3)
        raise e
    data = await _call(monkeypatch, _FakeClient(run=run), "ssh_cmd_run", {"command": "exit 3"})
    assert data['status'] == 'command_failed' and data['exit_code'] == 3
    assert _COMPLETED_FIELDS <= set(data), sorted(_COMPLETED_FIELDS - set(data))
    assert data['output'] == "out-line\n" and data['stderr'] == "err-line\n"
    assert data['pid'] == 4321 and data['handle_id'] == 7
    assert data['stdout'] == data['output'], "the old name stays as an alias"


@pytest.mark.asyncio
async def test_cmd_run_command_failed_without_a_handle_still_uses_output(monkeypatch):
    def run(*a, **k):
        raise CommandFailed(2, "o", "e")
    data = await _call(monkeypatch, _FakeClient(run=run), "ssh_cmd_run", {"command": "x"})
    assert data['status'] == 'command_failed'
    assert data['output'] == "o" and data['stderr'] == "e" and data['stdout'] == "o"


@pytest.mark.asyncio
async def test_cmd_run_sudo_required_is_a_status_not_an_error(monkeypatch):
    def run(*a, **k):
        raise SudoRequired("id", reason="sudo is not installed on this host")
    data = await _call(monkeypatch, _FakeClient(run=run), "ssh_cmd_run",
                       {"command": "id", "use_sudo": True})
    assert data['status'] == 'sudo_required'
    assert "not installed" in data['error']


@pytest.mark.asyncio
async def test_cmd_run_description_names_only_fields_the_responses_have():
    """The description's status list says which fields each status populates."""
    description = (await _tool("ssh_cmd_run")).description
    for status in ('success', 'command_failed'):
        line = next(ln for ln in description.splitlines() if ln.strip().startswith(f"- '{status}'"))
        promised = set(re.findall(r"`(\w+)`", line))
        assert promised and promised <= _COMPLETED_FIELDS, (status, promised - _COMPLETED_FIELDS)
    for status in ('sudo_required', 'cwd_not_found', 'io_timeout', 'wait_timeout',
                   'runtime_timeout', 'busy', 'error'):
        assert f"'{status}'" in description, f"status {status} is returned but not documented"


# --- use_sudo on a host without sudo: one explanation, everywhere --------------------------

def test_no_sudo_message_for_root_and_for_others():
    root = SshRunOperations_Linux(SimpleNamespace(user='root', capabilities={}))._no_sudo_message()
    other = SshRunOperations_Linux(SimpleNamespace(user='ann', capabilities={}))._no_sudo_message()
    assert "not installed" in root and "without use_sudo" in root
    assert "not installed" in other and "without use_sudo" not in other


@pytest.mark.asyncio
async def test_verify_sudo_explains_a_host_without_sudo(monkeypatch):
    def run(*a, **k):
        raise CommandFailed(127, "", "ash: sudo: not found")
    fake = _FakeClient(run=run, capabilities={'sudo': False})
    data = await _call(monkeypatch, fake, "ssh_conn_verify_sudo", {})
    assert data['available'] is False
    assert "not installed" in data['note'] and "without use_sudo" in data['note'], data


@pytest.mark.asyncio
async def test_verify_sudo_does_not_say_not_installed_when_sudo_asks_for_a_password(monkeypatch):
    def run(*a, **k):
        raise CommandFailed(1, "", "sudo: a password is required")
    fake = _FakeClient(run=run, capabilities={'sudo': True})
    data = await _call(monkeypatch, fake, "ssh_conn_verify_sudo", {})
    assert data['available'] is False, data
    # 2.0.0: the note is about the missing sudo_password instead
    assert "not installed" not in data['note'] and "sudo_password" in data['note'], data
    assert data['usable_now'] is False


# --- has_sudo must not contradict the capability probe ------------------------------------

def _probed_client(probe_output, sudo_password):
    import threading
    stream = SimpleNamespace(read=lambda: probe_output.encode())
    fake = SimpleNamespace(
        _client=SimpleNamespace(exec_command=lambda *a, **k: (None, stream, None)),
        _CAPABILITY_PROBE_SCRIPT="probe",
        _logger=SimpleNamespace(info=lambda *a: None, warning=lambda *a: None),
        _probe_sftp=lambda: True,
        _status_lock=threading.Lock(),
        _connection_status={'has_sudo': sudo_password is not None},
        capabilities={},
    )
    SshClient._probe_capabilities(fake)
    return fake


def _probe_text(**overrides):
    from cygnus_ssh_mcp import client as client_module
    keys = sorted(set(re.findall(r'echo "(\w+):yes"', client_module.SshClient._CAPABILITY_PROBE_SCRIPT)))
    assert 'sudo' in keys, "the probe script's output format changed - update this test"
    return "\n".join(f"{k}:{overrides.get(k, 'yes')}" for k in keys)


def test_has_sudo_is_false_when_the_probe_finds_no_sudo():
    """A login password counts as a sudo password, so has_sudo started out True on a root
    login to a router with no sudo at all - next to capabilities.sudo=False (1.7.0)."""
    fake = _probed_client(_probe_text(sudo='no'), sudo_password="pw")
    assert fake.capabilities['sudo'] is False
    assert fake._connection_status['has_sudo'] is False


def test_has_sudo_stays_true_when_the_probe_finds_sudo():
    fake = _probed_client(_probe_text(), sudo_password="pw")
    assert fake.capabilities['sudo'] is True
    assert fake._connection_status['has_sudo'] is True


# --- ssh_task_status(wait_seconds) -------------------------------------------------------

@pytest.mark.asyncio
async def test_task_status_without_wait_answers_at_once(monkeypatch):
    fake = _FakeClient(task_states=['running'])
    data = await _call(monkeypatch, fake, "ssh_task_status", {"pid": 10})
    assert data['running'] is True and 'waited_seconds' not in data
    assert fake.task_status_calls == 1


@pytest.mark.asyncio
async def test_task_status_wait_returns_as_soon_as_the_process_is_gone(monkeypatch):
    fake = _FakeClient(task_states=['running', 'exited'])
    data = await _call(monkeypatch, fake, "ssh_task_status", {"pid": 10, "wait_seconds": 30})
    assert data['status'] == 'exited' and data['running'] is False
    assert data['waited_seconds'] < 10, "must not sit out the full wait"


@pytest.mark.asyncio
async def test_task_status_wait_is_clamped_to_the_server_cap(monkeypatch):
    monkeypatch.setattr(server, 'max_foreground_wait', 0.5)
    fake = _FakeClient(task_states=['running'])
    data = await _call(monkeypatch, fake, "ssh_task_status", {"pid": 10, "wait_seconds": 600})
    assert data['running'] is True
    assert data['waited_seconds'] < 5, "a long wait must be clamped, or the client times out"


@pytest.mark.asyncio
async def test_task_status_wait_does_not_wait_for_an_exited_process(monkeypatch):
    fake = _FakeClient(task_states=['exited'])
    data = await _call(monkeypatch, fake, "ssh_task_status", {"pid": 10, "wait_seconds": 30})
    assert data['status'] == 'exited' and data['waited_seconds'] < 2
    assert fake.task_status_calls == 1


@pytest.mark.asyncio
async def test_task_status_schema_and_description_offer_the_wait():
    tool = await _tool("ssh_task_status")
    assert 'wait_seconds' in tool.inputSchema['properties']
    assert tool.inputSchema['properties']['wait_seconds'].get('minimum') == 0
    assert "wait_seconds" in tool.description


# --- host keys: the warning is on the tool an agent reaches for after a refusal -----------

@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["ssh_conn_add_host", "ssh_host_update"])
async def test_host_tools_warn_against_switching_host_key_checking_off(name):
    description = re.sub(r"\s+", " ", (await _tool(name)).description)
    assert "never set" in description and "'off'" in description, name


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["ssh_conn_add_host", "ssh_host_update"])
@pytest.mark.parametrize("params", [
    {"host_key_policy": "sometimes"},
    {"host_key_fingerprint": "SHA256:nope"},
    {"host_key_fingerprint": "MD5:aa:bb"},
])
async def test_invalid_host_key_settings_are_a_clean_error(monkeypatch, tmp_path, name, params):
    from cygnus_ssh_mcp.host_manager import SshHostManager
    manager = SshHostManager(config_path=tmp_path / "hosts.toml")
    manager.add_host(user="u", host="h.example", password="p", port=22)
    monkeypatch.setattr(server, 'host_manager', manager)
    args = {"user": "u", "host": "h.example", "password": "p"} if name == "ssh_conn_add_host" \
        else {"host_name": "u@h.example"}
    async with Client(server.mcp) as client:
        result = await client.call_tool(name, {**args, **params})
    data = json.loads(result.content[0].text)
    assert data['status'] == 'error', data
    assert "accept-new" in data['error'] or "SHA256:" in data['error'], data
    assert manager.get_host("u@h.example").get('host_key_policy') is None
    assert manager.get_host("u@h.example").get('host_key_fingerprint') is None

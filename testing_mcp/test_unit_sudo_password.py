"""2.0.0: the login password is never used for sudo.

Up to 1.7.x a host with a `password` and no `sudo_password` got its login password sent to
sudo. Now sudo with a password needs the host's own `sudo_password`, and a host entry that
relied on the old behaviour is told exactly what to add. No host is needed.
"""
import json
from types import SimpleNamespace

import pytest
from fastmcp import Client

import host_default
from cygnus_ssh_mcp import server
from cygnus_ssh_mcp.host_manager import SshHostManager
from cygnus_ssh_mcp.models import SshError, SudoRequired, sudo_password_missing_message
from cygnus_ssh_mcp.ops.run import SshRunOperations_Linux

LOGIN = "L0gin-pw"
SUDO = "Sud0-pw"


@pytest.fixture
def hosts(monkeypatch, tmp_path):
    monkeypatch.setattr(server, 'host_manager', SshHostManager(config_path=tmp_path / "hosts.toml"))
    host_default.use_connection(monkeypatch, None)
    return server.host_manager


async def call(tool, params):
    async with Client(server.mcp) as client:
        result = await host_default.call_without_default(client, tool, params)
    return json.loads(result.content[0].text)


def _capture_client(monkeypatch):
    """Record what ssh_conn_connect hands to SshClient, then stop the connect."""
    seen = {}

    def client(**kwargs):
        seen.update(kwargs)
        raise SshError("stopped by the test")
    monkeypatch.setattr(server, 'SshClient', client)
    return seen


# --- what reaches the connection ---------------------------------------------------------

@pytest.mark.asyncio
async def test_login_password_is_not_handed_over_as_sudo_password(monkeypatch, hosts):
    hosts.add_host(user="claude", host="192.0.2.30", password=LOGIN, port=22, alias="OLD")
    seen = _capture_client(monkeypatch)
    with pytest.raises(Exception):
        await call("ssh_conn_connect", {"host": "OLD"})
    assert seen['password'] == LOGIN
    assert seen['sudo_password'] is None


@pytest.mark.asyncio
async def test_a_configured_sudo_password_is_used(monkeypatch, hosts):
    hosts.add_host(user="claude", host="192.0.2.30", password=LOGIN, sudo_password=SUDO,
                   port=22, alias="NEW")
    seen = _capture_client(monkeypatch)
    with pytest.raises(Exception):
        await call("ssh_conn_connect", {"host": "NEW"})
    assert seen['sudo_password'] == SUDO


@pytest.mark.asyncio
async def test_add_host_does_not_copy_the_login_password(hosts):
    result = await call("ssh_conn_add_host", {"user": "u", "host": "h.example", "password": LOGIN})
    assert result['status'] == 'success', result
    assert not hosts.hosts['u@h.example'].get('sudo_password')
    assert LOGIN not in json.dumps(result)


# --- the error someone with a 1.x hosts file gets ----------------------------------------

def test_message_for_an_entry_that_relied_on_the_login_password():
    text = sudo_password_missing_message(has_login_password=True)
    assert "2.0.0" in text and "login password is no longer used for sudo" in text
    assert "sudo_password" in text and "ssh_host_update" in text and "Nothing was run" in text


def test_message_without_a_login_password_does_not_talk_about_upgrading():
    text = sudo_password_missing_message(has_login_password=False)
    assert "2.0.0" not in text and "sudo_password" in text


class _Stream:
    def __init__(self, data=b"", exit_code=0):
        self._data = data
        self.channel = SimpleNamespace(recv_exit_status=lambda: exit_code)

    def read(self):
        return self._data

    def close(self):
        pass


def _run_ops(password, sudo_password):
    """Run operations on a host whose sudo asks for a password."""
    def exec_command(command, timeout=None):
        return _Stream(), _Stream(exit_code=1), _Stream(b"sudo: a password is required\n")
    client = SimpleNamespace(password=password, sudo_password=sudo_password, user='claude',
                             capabilities={'bash': True},
                             _client=SimpleNamespace(exec_command=exec_command))
    return SshRunOperations_Linux(client)


def test_sudo_on_a_password_only_host_explains_the_change():
    with pytest.raises(SudoRequired) as info:
        _run_ops(password=LOGIN, sudo_password=None)._handle_sudo("systemctl restart nginx")
    text = str(info.value)
    assert "2.0.0" in text and "sudo_password" in text
    assert LOGIN not in text


def test_sudo_with_a_sudo_password_sends_it_on_stdin_not_in_the_command():
    command, password_on_stdin = _run_ops(password=LOGIN, sudo_password=SUDO)._handle_sudo("id")
    assert password_on_stdin is True
    assert command.startswith("sudo -k -S") and SUDO not in command and LOGIN not in command


# --- fixing it without a reconnect -------------------------------------------------------

@pytest.mark.asyncio
async def test_host_update_reaches_the_open_connection(monkeypatch, hosts):
    hosts.add_host(user="claude", host="192.0.2.30", password=LOGIN, port=22, alias="OLD")
    fake = SimpleNamespace(sudo_password=None, alias="OLD")
    server.conns.add("claude@192.0.2.30", fake, alias="OLD")
    result = await call("ssh_host_update", {"host": "OLD", "sudo_password": SUDO})
    assert result['status'] == 'success' and SUDO not in json.dumps(result)
    assert fake.sudo_password == SUDO
    await call("ssh_host_update", {"host": "OLD", "sudo_password": ""})
    assert fake.sudo_password is None


# --- ssh_conn_verify_sudo ----------------------------------------------------------------

class _SudoGroupHost:
    """In the sudo group, sudo asks for a password, none configured."""
    os_type = 'linux'
    alias = None
    password = LOGIN
    sudo_password = None
    capabilities = {'sudo': True}

    def run(self, command, *args, **kwargs):
        return SimpleNamespace(exit_code=1 if command.startswith("sudo -n") else 0)


@pytest.mark.asyncio
async def test_verify_sudo_says_use_sudo_will_not_work_yet(monkeypatch, hosts):
    host_default.use_connection(monkeypatch, _SudoGroupHost(), label='OLD')
    result = await call("ssh_conn_verify_sudo", {"host": "OLD"})
    assert result['passwordless'] is False and result['usable_now'] is False
    assert "sudo_password" in result['note'] and "2.0.0" in result['note']
    assert LOGIN not in json.dumps(result)

"""
What the tester's 2.0.0 retest found (2026-12-22): a failed download emptied an existing
local file, a wrong sudo password read as "no sudo", has_sudo followed the hosts file,
and a value outside a fixed list got the raw validation error. No host needed.
"""
import json
import logging
import os
from types import SimpleNamespace

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

import host_default
from cygnus_ssh_mcp import server
from cygnus_ssh_mcp.host_manager import SshHostManager
from cygnus_ssh_mcp.models import (
    SshError, SudoRequired, sudo_password_missing_message, sudo_password_rejected_message)
from cygnus_ssh_mcp.ops.file import SshFileOperations
from cygnus_ssh_mcp.param_names import resolve_arguments

WRONG = "Wr0ng-sudo-pw"


@pytest.fixture
def hosts(monkeypatch, tmp_path):
    monkeypatch.setattr(server, 'host_manager', SshHostManager(config_path=tmp_path / "hosts.toml"))
    host_default.use_connection(monkeypatch, None)
    return server.host_manager


async def call(tool, params):
    async with Client(server.mcp) as client:
        result = await host_default.call_without_default(client, tool, params)
    return json.loads(result.content[0].text)


# --- a failed download leaves the local side as it was ------------------------------------

class _Sftp:
    """Like paramiko: the local file is opened for writing before the remote one is."""
    def __init__(self, content):
        self.content = content

    def get(self, remote_path, local_path, callback=None):
        with open(local_path, 'wb') as f:
            if self.content is None:
                raise FileNotFoundError(2, "No such file")
            f.write(self.content)

    def close(self):
        pass


def _download(content, local_path):
    ops = SimpleNamespace(ssh_client=SimpleNamespace(open_sftp=lambda: _Sftp(content)),
                          logger=logging.getLogger("test"))
    SshFileOperations.get(ops, "/remote/x.txt", str(local_path))


def test_failed_download_keeps_the_existing_local_file(tmp_path):
    target = tmp_path / "precious.txt"
    target.write_bytes(b"precious\n")
    with pytest.raises(SshError):
        _download(None, target)
    assert target.read_bytes() == b"precious\n"
    assert os.listdir(tmp_path) == ["precious.txt"]


def test_failed_download_leaves_no_empty_file(tmp_path):
    with pytest.raises(SshError):
        _download(None, tmp_path / "new.txt")
    assert os.listdir(tmp_path) == []


def test_successful_download_replaces_the_local_file(tmp_path):
    target = tmp_path / "x.txt"
    target.write_bytes(b"old")
    _download(b"new content", target)
    assert target.read_bytes() == b"new content"
    assert os.listdir(tmp_path) == ["x.txt"]


class _NoSuchRemoteFile:
    os_type = 'linux'
    alias = None
    host = '192.0.2.40'
    user = 'claude'
    capabilities = {}

    def get(self, remote_path, local_path):
        raise SshError("SFTP get failed: [Errno 2] No such file")


@pytest.mark.asyncio
async def test_failed_download_removes_the_folders_create_dirs_made(monkeypatch, hosts, tmp_path):
    host_default.use_connection(monkeypatch, _NoSuchRemoteFile(), label='H')
    (tmp_path / "kept").mkdir()
    with pytest.raises(ToolError) as error:
        await call("ssh_file_transfer", {
            "host": "H", "direction": "download", "remote_path": "/nope/x.txt",
            "local_path": str(tmp_path / "kept" / "a" / "b" / "x.txt"), "create_dirs": True})
    assert "does not exist on" in str(error.value)
    assert os.listdir(tmp_path / "kept") == []


# --- a wrong sudo password ----------------------------------------------------------------

class _WrongSudoPassword:
    os_type = 'linux'
    alias = None
    password = "login"
    sudo_password = WRONG
    hosts_file = "/home/u/hosts.toml"
    capabilities = {'sudo': True}

    def run(self, command, *args, sudo=False, **kwargs):
        if sudo:
            raise SudoRequired(command, reason=sudo_password_rejected_message(self.hosts_file))
        return SimpleNamespace(exit_code=1)


@pytest.mark.asyncio
async def test_verify_sudo_with_a_wrong_password_does_not_say_there_is_no_sudo(monkeypatch, hosts):
    host_default.use_connection(monkeypatch, _WrongSudoPassword(), label='H')
    result = await call("ssh_conn_verify_sudo", {"host": "H"})
    assert result['available'] is True and result['requires_password'] is True
    assert result['usable_now'] is False
    assert "rejected" in result['note'] and "/home/u/hosts.toml" in result['note']
    assert WRONG not in json.dumps(result)


def test_messages_name_the_hosts_file_in_use():
    assert "(/etc/x/hosts.toml)" in sudo_password_missing_message(hosts_file="/etc/x/hosts.toml")
    assert "(/etc/x/hosts.toml)" in sudo_password_rejected_message("/etc/x/hosts.toml")
    assert "in the hosts file; that is preferred" in sudo_password_missing_message()


# --- has_sudo is about the host, not the hosts file ---------------------------------------

def test_has_sudo_is_true_on_a_host_with_sudo_and_no_sudo_password():
    from test_unit_tool_response_contract import _probed_client, _probe_text
    fake = _probed_client(_probe_text(), sudo_password=None)
    assert fake._connection_status['has_sudo'] is True


# --- a value that is not in a parameter's fixed list --------------------------------------

_PROPERTIES = {'line_endings': {'enum': ['keep', 'lf', 'crlf'], 'type': 'string'}}


def test_value_outside_the_list_is_refused_in_a_sentence():
    with pytest.raises(ToolError) as error:
        resolve_arguments('ssh_file_transfer', {'line_endings': 'unix'}, _PROPERTIES, [])
    message = str(error.value)
    assert "'line_endings' must be one of 'keep', 'lf', 'crlf'" in message
    assert 'unix' not in message and 'pydantic' not in message


def test_value_in_another_case_is_still_taken():
    used, _ = resolve_arguments('ssh_file_transfer', {'line_endings': 'CRLF'}, _PROPERTIES, [])
    assert used == {'line_endings': 'crlf'}

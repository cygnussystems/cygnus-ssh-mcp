"""Host-key verification (1.7.0): accept-new (TOFU), strict, off, and pinning.

Runs paramiko's real client connect against a tiny in-process paramiko SSH
server on 127.0.0.1, so the whole verification path is exercised (paramiko's
own known-key check, our missing-key policies, the pin check) without a VM.
"""
import socket
import threading

import paramiko
import pytest

from cygnus_ssh_mcp import host_keys


class _AcceptAll(paramiko.ServerInterface):
    def get_allowed_auths(self, username):
        return "password"

    def check_auth_password(self, username, password):
        return paramiko.AUTH_SUCCESSFUL


class _TinySshServer:
    """Accepts SSH connections on 127.0.0.1 with a given host key; any password works."""

    def __init__(self, host_key):
        self.host_key = host_key
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(5)
        self.port = self._sock.getsockname()[1]
        self._transports = []
        self._stop = False
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while not self._stop:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            t = paramiko.Transport(conn)
            t.add_server_key(self.host_key)
            try:
                t.start_server(server=_AcceptAll())
            except Exception:
                continue
            self._transports.append(t)

    def close(self):
        self._stop = True
        self._sock.close()
        for t in self._transports:
            t.close()


@pytest.fixture
def known_hosts(tmp_path, monkeypatch):
    path = tmp_path / "mcp_known_hosts"
    monkeypatch.setenv("MCP_SSH_KNOWN_HOSTS", str(path))
    monkeypatch.delenv("MCP_SSH_HOST_KEY_POLICY", raising=False)
    # Keep the developer's real ~/.ssh/known_hosts out of it.
    monkeypatch.setattr(paramiko.SSHClient, "load_system_host_keys", lambda self, filename=None: None)
    return path


@pytest.fixture
def key_a():
    return paramiko.ECDSAKey.generate()


@pytest.fixture
def key_b():
    return paramiko.ECDSAKey.generate()


@pytest.fixture
def server_factory():
    servers = []

    def make(key):
        s = _TinySshServer(key)
        servers.append(s)
        return s

    yield make
    for s in servers:
        s.close()


def _connect(port, policy=None, pin=None):
    client = paramiko.SSHClient()
    host_keys.configure_client(client, policy, host_keys.validate_fingerprint(pin))
    try:
        client.connect("127.0.0.1", port=port, username="u", password="p",
                       look_for_keys=False, allow_agent=False, timeout=10)
        host_keys.check_pin(client, "127.0.0.1", port, host_keys.validate_fingerprint(pin))
    except paramiko.BadHostKeyException as e:
        client.close()
        raise host_keys.refusal_from_bad_host_key(e) from e
    except Exception:
        client.close()
        raise
    return client


def test_fingerprint_matches_openssh_format(key_a):
    fp = host_keys.fingerprint(key_a)
    assert fp.startswith("SHA256:")
    assert not fp.endswith("=")
    assert len(fp) == len("SHA256:") + 43


def test_known_hosts_name_uses_brackets_off_port_22():
    assert host_keys.known_hosts_name("example.com", 22) == "example.com"
    assert host_keys.known_hosts_name("example.com", 2222) == "[example.com]:2222"


def test_accept_new_records_unknown_host(known_hosts, key_a, server_factory):
    srv = server_factory(key_a)
    _connect(srv.port).close()

    text = known_hosts.read_text()
    assert f"[127.0.0.1]:{srv.port} " in text
    assert key_a.get_base64() in text


def test_accept_new_accepts_same_key_again(known_hosts, key_a, server_factory):
    srv = server_factory(key_a)
    _connect(srv.port).close()
    _connect(srv.port).close()
    assert known_hosts.read_text().count("\n") == 1  # recorded once


def test_accept_new_refuses_changed_key(known_hosts, key_a, key_b, server_factory):
    srv = server_factory(key_a)
    _connect(srv.port).close()
    port = srv.port
    srv.close()

    # Same host:port, different key ("reinstalled" - or intercepted).
    impostor = _TinySshServer.__new__(_TinySshServer)
    _TinySshServer.__init__(impostor, key_b)
    try:
        # Rewrite the record to point at the impostor's port so it's the same name.
        known_hosts.write_text(known_hosts.read_text().replace(f":{port} ", f":{impostor.port} "))
        with pytest.raises(host_keys.HostKeyRefused) as exc:
            _connect(impostor.port)
        msg = str(exc.value)
        assert "has changed" in msg
        assert host_keys.fingerprint(key_b) in msg
        assert host_keys.fingerprint(key_a) in msg
    finally:
        impostor.close()


def test_accept_new_refuses_when_host_known_under_other_key_type(known_hosts, key_a, server_factory):
    srv = server_factory(key_a)
    other_type = paramiko.RSAKey.generate(1024)
    known_hosts.write_text(f"[127.0.0.1]:{srv.port} ssh-rsa {other_type.get_base64()}\n")
    with pytest.raises(host_keys.HostKeyRefused, match="has changed"):
        _connect(srv.port)


def test_strict_refuses_unknown_host(known_hosts, key_a, server_factory):
    srv = server_factory(key_a)
    with pytest.raises(host_keys.HostKeyRefused) as exc:
        _connect(srv.port, policy="strict")
    assert "strict" in str(exc.value)
    assert host_keys.fingerprint(key_a) in str(exc.value)
    assert not known_hosts.exists()


def test_strict_accepts_known_host(known_hosts, key_a, server_factory):
    srv = server_factory(key_a)
    known_hosts.write_text(f"[127.0.0.1]:{srv.port} {key_a.get_name()} {key_a.get_base64()}\n")
    _connect(srv.port, policy="strict").close()


def test_off_accepts_anything_and_records_nothing(known_hosts, key_a, key_b, server_factory):
    srv = server_factory(key_a)
    known_hosts.write_text(f"[127.0.0.1]:{srv.port} {key_b.get_name()} {key_b.get_base64()}\n")
    _connect(srv.port, policy="off").close()  # recorded key differs, still accepted
    assert key_a.get_base64() not in known_hosts.read_text()


def test_pin_match_accepts_unknown_host_even_when_strict(known_hosts, key_a, server_factory):
    srv = server_factory(key_a)
    _connect(srv.port, policy="strict", pin=host_keys.fingerprint(key_a)).close()


def test_pin_mismatch_refuses(known_hosts, key_a, key_b, server_factory):
    srv = server_factory(key_a)
    with pytest.raises(host_keys.HostKeyRefused, match="pinned fingerprint"):
        _connect(srv.port, pin=host_keys.fingerprint(key_b))


def test_pin_mismatch_advice_is_about_the_pin(known_hosts, key_a, key_b, server_factory):
    """A pin is checked whatever the known-hosts files say, so the refusal must not tell
    the user to edit a known-hosts file (it did up to 1.7.0), and must name the presented
    key so the pin can be replaced."""
    srv = server_factory(key_a)
    with pytest.raises(host_keys.HostKeyRefused) as exc:
        _connect(srv.port, pin=host_keys.fingerprint(key_b))
    message = str(exc.value)
    assert "remove the old entry" not in message
    assert f'host_key_fingerprint="{host_keys.fingerprint(key_a)}"' in message
    assert "does not help" in message


def test_pin_checked_even_when_policy_off(known_hosts, key_a, key_b, server_factory):
    srv = server_factory(key_a)
    with pytest.raises(host_keys.HostKeyRefused, match="pinned fingerprint"):
        _connect(srv.port, policy="off", pin=host_keys.fingerprint(key_b))


def test_known_hosts_file_created_0600(known_hosts, key_a, server_factory):
    import os
    srv = server_factory(key_a)
    _connect(srv.port).close()
    if os.name != "nt":
        assert (known_hosts.stat().st_mode & 0o777) == 0o600


@pytest.mark.parametrize("value,expected", [
    (None, None), ("", None), ("Strict", "strict"), ("accept-new", "accept-new"), ("off", "off"),
])
def test_validate_policy(value, expected):
    assert host_keys.validate_policy(value) == expected


def test_validate_policy_rejects_unknown():
    with pytest.raises(ValueError):
        host_keys.validate_policy("yes")


def test_validate_fingerprint():
    assert host_keys.validate_fingerprint(None) is None
    assert host_keys.validate_fingerprint("SHA256:abcdefghijklmnopqrstuvwxyz=") == "SHA256:abcdefghijklmnopqrstuvwxyz"
    with pytest.raises(ValueError):
        host_keys.validate_fingerprint("MD5:aa:bb")


def test_env_overrides_default_policy(monkeypatch):
    monkeypatch.setenv("MCP_SSH_HOST_KEY_POLICY", "strict")
    assert host_keys.default_policy() == "strict"
    monkeypatch.setenv("MCP_SSH_HOST_KEY_POLICY", "bogus")
    assert host_keys.default_policy() == "accept-new"


def test_ssh_client_reports_bad_setting_as_ssh_error(known_hosts):
    """A mistyped host_key_policy/fingerprint in the hosts file fails the connect with a
    clear SshError naming the host - before any network traffic."""
    from cygnus_ssh_mcp.client import SshClient
    from cygnus_ssh_mcp.models import SshError
    with pytest.raises(SshError, match="Invalid host-key setting for u@example.invalid"):
        SshClient(host="example.invalid", user="u", password="p", host_key_policy="yes")
    with pytest.raises(SshError, match="Invalid host-key setting"):
        SshClient(host="example.invalid", user="u", password="p", host_key_fingerprint="MD5:x")

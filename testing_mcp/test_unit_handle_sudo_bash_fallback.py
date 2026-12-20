from cygnus_ssh_mcp.ops.run import SshRunOperations_Linux


class _FakeStream:
    """Minimal stand-in for paramiko's exec_command file-like returns."""
    def __init__(self, data=b""):
        self._data = data

    def read(self):
        return self._data

    def close(self):
        pass


class _FakeChannel:
    def __init__(self, exit_status):
        self._exit_status = exit_status

    def recv_exit_status(self):
        return self._exit_status


class _FakeStdout(_FakeStream):
    def __init__(self, exit_status):
        super().__init__(b"")
        self.channel = _FakeChannel(exit_status)


class _FakeParamikoClient:
    """Stands in for ssh_client._client, whose exec_command _handle_sudo uses
    directly for its passwordless sudo pre-check."""
    def __init__(self, sudo_n_exit_code, sudo_n_stderr=b""):
        self._sudo_n_exit_code = sudo_n_exit_code
        self._sudo_n_stderr = sudo_n_stderr

    def exec_command(self, cmd, timeout=5):
        return _FakeStream(), _FakeStdout(self._sudo_n_exit_code), _FakeStream(self._sudo_n_stderr)


class _FakeSshClient:
    """Minimal stand-in - _handle_sudo only reads .capabilities/.sudo_password
    and ._client.exec_command (the passwordless sudo pre-check)."""
    def __init__(self, capabilities=None, sudo_password=None, sudo_n_exit_code=0, sudo_n_stderr=b""):
        self.capabilities = capabilities if capabilities is not None else {}
        self.sudo_password = sudo_password
        self._client = _FakeParamikoClient(sudo_n_exit_code, sudo_n_stderr)


def _make_ops(**kwargs):
    return SshRunOperations_Linux(_FakeSshClient(**kwargs))


def test_handle_sudo_passwordless_prefers_bash_when_present():
    ops = _make_ops(capabilities={'bash': True}, sudo_n_exit_code=0)
    cmd, pwd_attempted = ops._handle_sudo("whoami")
    assert cmd == "sudo -n bash -c whoami"
    assert pwd_attempted is False


def test_handle_sudo_passwordless_falls_back_to_sh_when_bash_confirmed_missing():
    """Regression test: live-verified on FreeBSD (sudo present, bash absent)
    that "sudo -n bash -c ..." fails with "sudo: bash: command not found" -
    sudo execs the named shell as its target command, independent of what
    shell is invoking sudo itself."""
    ops = _make_ops(capabilities={'bash': False}, sudo_n_exit_code=0)
    cmd, pwd_attempted = ops._handle_sudo("whoami")
    assert cmd == "sudo -n sh -c whoami"
    assert pwd_attempted is False


def test_handle_sudo_passwordless_prefers_bash_when_unconfirmed():
    """macOS/Windows never populate .capabilities (empty dict) - an
    unconfirmed capability must default to 'assume present', preserving
    today's exact behavior on those platforms."""
    ops = _make_ops(capabilities={}, sudo_n_exit_code=0)
    cmd, _ = ops._handle_sudo("whoami")
    assert cmd == "sudo -n bash -c whoami"


def test_handle_sudo_password_path_falls_back_to_sh_without_bash():
    """Live-verified on FreeBSD: sudo execs the named shell as its target, so a
    bash-less host needs 'sh -c'. The old `<<<` here-string also broke under a
    plain POSIX sh login shell."""
    ops = _make_ops(
        capabilities={'bash': False}, sudo_password="secret",
        sudo_n_exit_code=1, sudo_n_stderr=b"sudo: a password is required"
    )
    cmd, pwd_attempted = ops._handle_sudo("whoami")
    assert pwd_attempted is True
    assert cmd == "sudo -k -S -p '' sh -c whoami"


def test_handle_sudo_password_path_prefers_bash_when_present():
    ops = _make_ops(
        capabilities={'bash': True}, sudo_password="secret",
        sudo_n_exit_code=1, sudo_n_stderr=b"sudo: a password is required"
    )
    cmd, pwd_attempted = ops._handle_sudo("whoami")
    assert pwd_attempted is True
    assert cmd == "sudo -k -S -p '' bash -c whoami"


def test_handle_sudo_never_puts_the_password_in_the_command():
    """Until 1.7.0 the command was "printf '%s\\n' <pw> | sudo -S ...": the
    password sat in the login shell's argv (any user on the host could read it
    with ps) and in the server's own 'Executing command' log line."""
    ops = _make_ops(
        capabilities={'bash': True}, sudo_password="s3cr3t-pw",
        sudo_n_exit_code=1, sudo_n_stderr=b"sudo: a password is required"
    )
    cmd, _ = ops._handle_sudo("cat /etc/shadow")
    assert "s3cr3t-pw" not in cmd


class _RecordingChannel:
    def __init__(self):
        self.sent = b""
        self.write_closed = False

    def sendall(self, data):
        assert not self.write_closed
        self.sent += data

    def shutdown_write(self):
        self.write_closed = True


def test_send_sudo_password_writes_one_line_then_closes_stdin():
    """The password goes to the started command's stdin as one line; stdin is
    then closed so the user's command sees EOF, as it did behind the old pipe."""
    ops = _make_ops(sudo_password="s3cr3t-pw")
    chan = _RecordingChannel()
    ops._send_sudo_password(chan)
    assert chan.sent == b"s3cr3t-pw\n"
    assert chan.write_closed is True


# --- sudo_required must reach the caller as SudoRequired (found by the LLM tester, 1.7.1) ---

def test_handle_sudo_without_password_raises_sudo_required():
    """Up to 1.7.0 SudoRequired was wrapped in a plain SshError ("Failed during sudo
    pre-check"), so ssh_cmd_run answered 'error' instead of the documented 'sudo_required'."""
    from cygnus_ssh_mcp.models import SudoRequired
    ops = _make_ops(sudo_n_exit_code=1, sudo_n_stderr=b"sudo: a password is required\n")
    try:
        ops._handle_sudo("whoami")
    except SudoRequired:
        return
    raise AssertionError("expected SudoRequired")


def test_handle_sudo_without_sudo_binary_says_so():
    from cygnus_ssh_mcp.models import SudoRequired
    client = _FakeSshClient(sudo_n_exit_code=127, sudo_n_stderr=b"ash: sudo: not found\n")
    client.user = 'root'
    ops = SshRunOperations_Linux(client)
    try:
        ops._handle_sudo("whoami")
    except SudoRequired as e:
        assert "not installed" in str(e)
        assert "without use_sudo" in str(e), "a root login should be told to drop use_sudo"
        return
    raise AssertionError("expected SudoRequired")


def test_handle_sudo_without_sudo_binary_non_root():
    from cygnus_ssh_mcp.models import SudoRequired
    client = _FakeSshClient(sudo_n_exit_code=127, sudo_n_stderr=b"sh: sudo: not found\n")
    client.user = 'someone'
    try:
        SshRunOperations_Linux(client)._handle_sudo("whoami")
    except SudoRequired as e:
        assert "not installed" in str(e) and "without use_sudo" not in str(e)
        return
    raise AssertionError("expected SudoRequired")

"""The POSIX task launcher can hold the sudo password: it must reach the host over
stdin, never as part of a command line (where ps shows it to every user)."""
from cygnus_ssh_mcp.ops.task import SshTaskOperations_Linux, SshTaskOperations_Win


class _FakeSshClient:
    def __init__(self, sudo_password=None):
        self.capabilities = {}
        self.sudo_password = sudo_password


def test_posix_launch_script_is_not_embedded_in_the_create_command():
    ops = SshTaskOperations_Linux(_FakeSshClient(sudo_password="s3cr3t-pw"))
    execution_cmd, script_content, create_cmd = ops._build_launch_script(
        "sleep 60", "/tmp/out.log", "/tmp/out.log", True)
    assert "s3cr3t-pw" in script_content          # the script itself does hold it
    assert "s3cr3t-pw" not in create_cmd
    assert "s3cr3t-pw" not in execution_cmd
    assert "sleep 60" not in create_cmd           # nothing of the script is inline
    assert create_cmd.startswith("umask 077; cat > /tmp/launch_script_")


def test_script_goes_over_stdin_on_posix_only():
    assert SshTaskOperations_Linux.SCRIPT_VIA_STDIN is True
    assert SshTaskOperations_Win.SCRIPT_VIA_STDIN is False


# --- a sudo launch on a host without sudo explains itself (1.7.1) -------------------------

class _Stream:
    def __init__(self, data=b"", exit_status=0):
        self._data = data
        self.channel = self
        self._exit_status = exit_status

    def read(self):
        return self._data

    def recv_exit_status(self):
        return self._exit_status

    def write(self, data):
        pass

    def flush(self):
        pass

    def shutdown_write(self):
        pass

    def close(self):
        pass


class _LaunchFailsClient:
    """exec_command #1 creates the launcher (ok); #2 runs it and fails the way the POSIX
    launcher does when sudo can't be used: exit 1 and a SUDO_FAILED: marker on stderr."""
    def __init__(self, capabilities, user, marker_detail):
        from cygnus_ssh_mcp.ops.run import SshRunOperations_Linux
        self.capabilities = capabilities
        self.sudo_password = "pw"
        self.user = user
        self._calls = 0
        self._marker = f"SUDO_FAILED:{marker_detail}".encode()
        self._client = self
        self.run_ops = SshRunOperations_Linux(self)

    def exec_command(self, cmd, timeout=None):
        self._calls += 1
        if self._calls == 1:
            return _Stream(), _Stream(), _Stream()
        return _Stream(), _Stream(exit_status=1), _Stream(self._marker)


def _launch_error(capabilities, user="root", detail=" sh: sudo: not found"):
    import pytest
    from cygnus_ssh_mcp.models import SshError
    ops = SshTaskOperations_Linux(_LaunchFailsClient(capabilities, user, detail))
    with pytest.raises(SshError) as exc:
        ops.launch_task("true", stdout_log="/tmp/x.log", sudo=True)
    return str(exc.value)


def test_sudo_launch_without_sudo_binary_tells_root_to_drop_use_sudo():
    message = _launch_error({'sudo': False})
    assert "NOT launched" in message and "not installed" in message
    assert "without use_sudo" in message


def test_sudo_launch_without_sudo_binary_non_root():
    message = _launch_error({'sudo': False}, user="ann")
    assert "not installed" in message and "without use_sudo" not in message


def test_sudo_launch_with_a_wrong_password_says_the_password_was_rejected():
    """Same words as ssh_cmd_run, not sudo's raw 'Sorry, try again.' (2.0.0 retest)."""
    for detail in (" sudo: 3 incorrect password attempts", " Sorry, try again."):
        message = _launch_error({'sudo': True}, detail=detail)
        assert "NOT launched" in message and "rejected the sudo_password" in message
        assert "not installed" not in message and "try again" not in message


def test_sudo_launch_failure_on_a_host_with_sudo_keeps_the_sudo_error():
    message = _launch_error({'sudo': True}, detail=" sudo: a terminal is required.")
    assert "sudo failed: sudo: a terminal is required. Check" in message
    assert "not installed" not in message

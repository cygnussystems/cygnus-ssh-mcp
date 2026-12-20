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

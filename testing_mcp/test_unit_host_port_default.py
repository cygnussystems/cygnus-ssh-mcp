"""A host entry without 'port' uses 22 (it was silently skipped until 1.7.0)."""
from cygnus_ssh_mcp.host_manager import SshHostManager


def test_host_without_port_defaults_to_22(tmp_path):
    cfg = tmp_path / "hosts.toml"
    cfg.write_text(
        '["admin@a.example.com"]\npassword = "x"\n\n'
        '["deploy@b.example.com"]\nkeyfile = "~/.ssh/id_ed25519"\nport = 2222\n',
        encoding="utf-8")
    hosts = SshHostManager(cfg).hosts
    assert hosts["admin@a.example.com"]["port"] == 22
    assert hosts["deploy@b.example.com"]["port"] == 2222


def test_host_without_credentials_is_still_skipped(tmp_path):
    cfg = tmp_path / "hosts.toml"
    cfg.write_text('["admin@a.example.com"]\nport = 22\n', encoding="utf-8")
    assert SshHostManager(cfg).hosts == {}

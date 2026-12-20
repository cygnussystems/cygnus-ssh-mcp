"""Every TOML host example in the public docs must load as a hosts file.

The docs used unquoted section names (`[user@host]`) for a long time: that is not
valid TOML, and one such section makes the whole hosts file fail to load."""
import re
from pathlib import Path

import pytest

from cygnus_ssh_mcp.host_manager import SshHostManager

ROOT = Path(__file__).resolve().parent.parent
DOC_FILES = sorted(
    [ROOT / "README.md", ROOT / "ssh_hosts.example.toml"]
    + list((ROOT / "docs").glob("*.md"))
    + list((ROOT / "skills").rglob("*.md"))
)


def _toml_blocks():
    for path in DOC_FILES:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".toml":
            yield path.name, text
            continue
        for i, block in enumerate(re.findall(r"```toml\n(.*?)```", text, flags=re.S)):
            yield f"{path.name}#{i}", block


BLOCKS = list(_toml_blocks())


def test_docs_have_toml_examples():
    assert len(BLOCKS) >= 10


@pytest.mark.parametrize("name,block", BLOCKS, ids=[b[0] for b in BLOCKS])
def test_toml_example_loads_as_hosts_file(name, block, tmp_path):
    sections = re.findall(r"^\s*\[.*\]\s*$", block, flags=re.M)
    cfg = tmp_path / "hosts.toml"
    cfg.write_text(block, encoding="utf-8")
    hosts = SshHostManager(cfg).hosts          # raises on a TOML syntax error
    assert len(hosts) == len(sections), f"{name}: a host in this example is skipped"

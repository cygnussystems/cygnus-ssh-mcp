"""Fail unless every place that holds the release version agrees.

    python scripts/check_versions.py            # pyproject, __init__, server.json agree
    python scripts/check_versions.py v1.7.0     # ...and match this tag

Run by publish.yml before anything is built or published.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv):
    pyproject = re.search(r'(?m)^version\s*=\s*"([^"]+)"',
                          (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1)
    init = re.search(r'(?m)^__version__\s*=\s*"([^"]+)"',
                     (ROOT / "src/cygnus_ssh_mcp/__init__.py").read_text(encoding="utf-8")).group(1)
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    found = {
        "pyproject.toml": pyproject,
        "src/cygnus_ssh_mcp/__init__.py": init,
        "server.json version": server["version"],
    }
    for i, pkg in enumerate(server.get("packages", [])):
        found[f"server.json packages[{i}].version"] = pkg["version"]
    if len(argv) > 1:
        found["git tag"] = argv[1].removeprefix("refs/tags/").removeprefix("v")

    if len(set(found.values())) != 1:
        for where, version in found.items():
            print(f"  {version:<10} {where}")
        print("Version mismatch - fix these before releasing.")
        return 1
    print(f"All versions agree: {pyproject}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

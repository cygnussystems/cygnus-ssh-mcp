"""
Configuration for cross-platform test matrix.

Defines runner machines and target platforms for the 3x3 test matrix.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Single source of truth: every host's address and credentials come from
# testing_mcp/.env (<PREFIX>_SSH_HOST / _PORT / _USER / _PASSWORD), the same
# file the test suites read. Nothing secret is written in this file.
load_dotenv(Path(__file__).resolve().parent.parent / 'testing_mcp' / '.env')


def _ssh(prefix: str) -> dict:
    """host/port/user/password for one machine, read from <PREFIX>_SSH_*."""
    return {
        'host': os.environ.get(f'{prefix}_SSH_HOST'),
        'port': int(os.environ.get(f'{prefix}_SSH_PORT', 22)),
        'user': os.environ.get(f'{prefix}_SSH_USER'),
        'password': os.environ.get(f'{prefix}_SSH_PASSWORD'),
    }


# All hosts defined in testing_mcp/.env. The matrix uses linux/windows/macos;
# the limited-platform hosts are listed so every credential has one home.
HOSTS = {name: _ssh(name.upper()) for name in
         ('linux', 'windows', 'macos', 'alpine', 'freebsd', 'openwrt', 'synology')}


def missing_credentials(name: str) -> list:
    """Names of the .env keys that are unset for one host."""
    return [f'{name.upper()}_SSH_{k.upper()}' for k in ('host', 'user', 'password')
            if not HOSTS[name][k]]


_LINUX, _WINDOWS, _MACOS = HOSTS['linux'], HOSTS['windows'], HOSTS['macos']

# Runner machines - these execute the tests
RUNNERS = {
    'linux': {
        **_LINUX,
        'alias': 'linux-test',
        'home': f"/home/{_LINUX['user']}",
        'python': 'python3',
        'venv_activate': 'source venv/bin/activate',
        'path_sep': '/',
    },
    'windows': {
        **_WINDOWS,
        'alias': 'win-server-2016',
        'home': f"C:\\Users\\{_WINDOWS['user']}",
        # NOTE: python path unverified on win-server-2016 (the old win-test VM this
        # replaced had Python at this path, but win-server-2016 hasn't been checked
        # as a runner - it was only ever used as a target before 2026-07-05).
        'python': 'C:\\Program Files\\Python312\\python.exe',  # Full path for SSH sessions (no quotes, use & in PS)
        'venv_activate': '.\\venv\\Scripts\\Activate.ps1',
        'path_sep': '\\',
    },
    'macos': {
        **_MACOS,
        'alias': 'MACBOOK-2015',
        'home': f"/Users/{_MACOS['user']}",
        # NOTE: plain 'python3' on PATH may still resolve to Apple's bundled 3.9.6
        # (too old for this project's >=3.10 requirement) - Python 3.13.15 was
        # installed via python.org's installer at /usr/local/bin/python3 on
        # 2026-09-25 (not yet verified as a matrix runner).
        'python': '/usr/local/bin/python3',
        'venv_activate': 'source venv/bin/activate',
        'path_sep': '/',
    },
}

# Target platforms - tests connect TO these
TARGETS = {name: dict(HOSTS[name]) for name in ('linux', 'windows', 'macos')}

# Test workspace directory name (created in runner's home)
MATRIX_WORKSPACE = 'mcp_matrix_test'

# Test dependencies to install alongside the wheel
TEST_DEPENDENCIES = [
    'pytest',
    'pytest-asyncio>=1.0',  # conftest uses loop_scope + asyncio_default_test_loop_scope
    'python-dotenv',
    'fastmcp',
]

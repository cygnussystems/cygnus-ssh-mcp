"""SSH host-key verification.

Until 1.7.0 every connection used paramiko's AutoAddPolicy, which accepts any
host key without checking it (a man-in-the-middle could impersonate any host).
Now each host has a policy:

- ``accept-new`` (default): trust on first use. An unknown host's key is
  accepted and recorded; a known host presenting a *different* key is refused.
- ``strict``: only hosts already in a known-hosts file are accepted.
- ``off``: accept any key (the old behaviour). Unsafe; for throwaway test hosts.

A host can also pin its key with ``host_key_fingerprint = "SHA256:..."``, which
is checked on every connect whatever the policy.

Known keys come from ``~/.ssh/known_hosts`` (read only, never written) and the
server's own file, ``~/.mcp_ssh_known_hosts``, which is the only file this
module writes. ``MCP_SSH_KNOWN_HOSTS`` overrides that file's location and
``MCP_SSH_HOST_KEY_POLICY`` overrides the default policy.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import threading
from pathlib import Path
from typing import Optional

import paramiko

from cygnus_ssh_mcp.models import SshError

log = logging.getLogger(__name__)

POLICIES = ("accept-new", "strict", "off")
DEFAULT_POLICY = "accept-new"

_write_lock = threading.Lock()


class HostKeyRefused(SshError):
    """The host's key couldn't be verified, so the connection was refused."""


def default_policy() -> str:
    value = os.environ.get("MCP_SSH_HOST_KEY_POLICY", "").strip().lower()
    if value in POLICIES:
        return value
    if value:
        log.warning(f"Ignoring invalid MCP_SSH_HOST_KEY_POLICY={value!r}; using {DEFAULT_POLICY!r}")
    return DEFAULT_POLICY


def validate_policy(policy: Optional[str]) -> Optional[str]:
    """Normalise a policy value; None/'' means 'use the default'. Raises ValueError."""
    if policy is None or policy == "":
        return None
    p = str(policy).strip().lower()
    if p not in POLICIES:
        raise ValueError(f"host_key_policy must be one of {', '.join(POLICIES)} (got {policy!r})")
    return p


def validate_fingerprint(fp: Optional[str]) -> Optional[str]:
    """Normalise a pinned fingerprint ('SHA256:<base64>'); None/'' means no pin. Raises ValueError."""
    if fp is None or fp == "":
        return None
    s = str(fp).strip()
    if not s.startswith("SHA256:") or len(s) < 20:
        raise ValueError("host_key_fingerprint must look like 'SHA256:<base64>' "
                         "(what `ssh-keygen -lf <key.pub>` prints)")
    return s.rstrip("=")


def fingerprint(key: paramiko.PKey) -> str:
    """OpenSSH-style SHA256 fingerprint of a public key: 'SHA256:<base64, no padding>'."""
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


def known_hosts_name(host: str, port: int) -> str:
    """The name a host is stored under in known_hosts files ('[host]:port' off port 22)."""
    return host if int(port) == 22 else f"[{host}]:{int(port)}"


def known_hosts_path() -> Optional[Path]:
    override = os.environ.get("MCP_SSH_KNOWN_HOSTS")
    if override:
        return Path(override).expanduser()
    try:
        return Path.home() / ".mcp_ssh_known_hosts"
    except RuntimeError:
        return None


def describe_key(key: paramiko.PKey) -> str:
    return f"{key.get_name()} {fingerprint(key)}"


class _AcceptNewPolicy(paramiko.MissingHostKeyPolicy):
    """Trust on first use. Only called by paramiko when no key of the presented
    type is known for the host (a known key that differs raises
    BadHostKeyException before this). If the host is known under a *different*
    key type, refuse too: that's a changed key as far as the user is concerned."""

    def __init__(self, store: Optional[Path]):
        self._store = store

    def missing_host_key(self, client, hostname, key):
        known = client.get_host_keys().lookup(hostname) or client._system_host_keys.lookup(hostname)
        if known:
            types = ", ".join(sorted(known.keys()))
            raise HostKeyRefused(
                f"Host key for {hostname} has changed: the host presented a {key.get_name()} key "
                f"({fingerprint(key)}), but only {types} key(s) are recorded for it. "
                f"{_fix_hint(hostname)}"
            )
        client.get_host_keys().add(hostname, key.get_name(), key)
        self._record(hostname, key)
        log.info(f"Recorded new host key for {hostname}: {describe_key(key)}")

    def _record(self, hostname, key):
        if self._store is None:
            log.warning(f"No known-hosts file available; {hostname}'s key is trusted for this session only")
            return
        line = f"{hostname} {key.get_name()} {key.get_base64()}\n"
        try:
            with _write_lock:
                fd = os.open(self._store, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "a", encoding="ascii") as f:
                    f.write(line)
        except OSError as e:
            log.warning(f"Couldn't record {hostname}'s host key in {self._store}: {e}; "
                        "it is trusted for this session only")


class _PinnedPolicy(paramiko.MissingHostKeyPolicy):
    """For a host with a pinned fingerprint that isn't in any known-hosts file:
    accept only the pinned key. (Nothing is recorded; the pin is the record.)"""

    def __init__(self, pin: str):
        self._pin = pin

    def missing_host_key(self, client, hostname, key):
        if fingerprint(key) != self._pin:
            raise HostKeyRefused(_pin_mismatch(hostname, key, self._pin))
        client.get_host_keys().add(hostname, key.get_name(), key)


class _RejectPolicy(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, client, hostname, key):
        raise HostKeyRefused(
            f"Host {hostname} is not in any known-hosts file and host_key_policy is 'strict'. "
            f"It presented a {key.get_name()} key with fingerprint {fingerprint(key)}. "
            f"If that's the right key (check it on the host with `ssh-keygen -lf` on its "
            f"/etc/ssh/ssh_host_*_key.pub), pin it with ssh_host_update "
            f"host_key_fingerprint=\"{fingerprint(key)}\", or add it to ~/.ssh/known_hosts."
        )


def _fix_hint(hostname: str) -> str:
    store = known_hosts_path()
    return (
        "This can mean the host was reinstalled or its SSH keys regenerated - or that "
        "something is intercepting the connection. Don't connect until the user has "
        "checked the key on the host itself (`ssh-keygen -lf /etc/ssh/ssh_host_*_key.pub`). "
        f"If the change is expected, remove the old entry for {hostname} from "
        f"{store if store else '~/.mcp_ssh_known_hosts'} (or ~/.ssh/known_hosts), or pin the "
        "new key with ssh_host_update host_key_fingerprint=..."
    )


def _pin_mismatch(hostname: str, key: paramiko.PKey, pin: str) -> str:
    return (
        f"Host key for {hostname} doesn't match its pinned fingerprint: the host presented "
        f"a {key.get_name()} key {fingerprint(key)}, but host_key_fingerprint is {pin}. "
        "This can mean the host was reinstalled or its SSH keys regenerated, that the pin "
        "was entered wrongly - or that something is intercepting the connection. Don't "
        "connect until the user has checked the key on the host itself "
        "(`ssh-keygen -lf /etc/ssh/ssh_host_*_key.pub`). If the presented key is the right "
        f"one, replace the pin with ssh_host_update host_key_fingerprint=\"{fingerprint(key)}\", "
        "or clear it with host_key_fingerprint=\"\" to go back to the host's host_key_policy. "
        "A pin is checked whatever the policy and known-hosts files say, so editing a "
        "known-hosts file does not help here."
    )


def configure_client(client: paramiko.SSHClient, policy: Optional[str], pin: Optional[str]) -> str:
    """Load known host keys and install the missing-key policy on a fresh SSHClient.
    Returns the effective policy name."""
    effective = validate_policy(policy) or default_policy()

    if effective == "off":
        # Accept anything - don't even load known keys, or a changed key would still
        # raise BadHostKeyException (pin, if set, is still checked by check_pin()).
        log.warning("host_key_policy is 'off': the host's key is not verified")
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        return effective

    try:
        client.load_system_host_keys()  # ~/.ssh/known_hosts, read only (never saved by us)
    except (OSError, paramiko.SSHException) as e:
        log.warning(f"Couldn't read ~/.ssh/known_hosts: {e}")

    store = known_hosts_path()
    if store is not None and store.exists():
        try:
            # Merge into the client's own key set WITHOUT client.load_host_keys(), which
            # would make paramiko rewrite the whole file on save (racing other servers).
            client.get_host_keys().load(str(store))
        except (OSError, paramiko.SSHException) as e:
            log.warning(f"Couldn't read {store}: {e}")

    if pin:
        client.set_missing_host_key_policy(_PinnedPolicy(pin))
    elif effective == "strict":
        client.set_missing_host_key_policy(_RejectPolicy())
    else:
        client.set_missing_host_key_policy(_AcceptNewPolicy(store))
    return effective


def check_pin(client: paramiko.SSHClient, host: str, port: int, pin: Optional[str]) -> None:
    """After connecting: verify the server key against the pin (if any)."""
    if not pin:
        return
    key = client.get_transport().get_remote_server_key()
    if fingerprint(key) != pin:
        raise HostKeyRefused(_pin_mismatch(known_hosts_name(host, port), key, pin))


def refusal_from_bad_host_key(e: paramiko.BadHostKeyException) -> HostKeyRefused:
    return HostKeyRefused(
        f"Host key for {e.hostname} has changed: the host presented a {e.key.get_name()} key "
        f"{fingerprint(e.key)}, but the recorded key is {fingerprint(e.expected_key)}. "
        + _fix_hint(e.hostname)
    )

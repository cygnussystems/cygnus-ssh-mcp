# SSH Host Configuration

## Overview

The MCP server uses a TOML configuration file to store SSH host credentials and settings. This allows you to pre-configure hosts and connect to them by name or alias rather than providing credentials each time.

## File Locations

The server looks for host configurations in this order:

1. **Explicit path** via `--config` command-line parameter
2. **User home directory**: `~/.mcp_ssh_hosts.toml`
3. **Current working directory**: `./mcp_ssh_hosts.toml`

**The file is created automatically the first time the server starts**, at whichever
of the paths above it resolves to (home directory takes priority if `--config` isn't
given). If none of these files exist yet, the server creates an empty one at the
home-directory path with a few commented-out example entries, and sets its
permissions to `0o600` (owner read/write only) immediately. You don't need to create
this file yourself before adding your first host - `ssh_conn_add_host` (or hand-editing
the file, if you prefer) both just work against whatever file already exists.

**If a file already exists at the resolved path, it is never overwritten or reset** -
auto-creation is skipped entirely in that case (`if not self.config_path.exists()`
in `SshHostManager._ensure_config_file`), so restarting the server, upgrading the
package, or reinstalling it can never wipe out hosts you've already configured.

## File Format

The TOML file uses section names in `user@hostname` format:

```toml
["user@hostname"]
password = "plaintext_password"    # Password authentication
keyfile = "~/.ssh/id_rsa"          # Key-based authentication (alternative to password)
key_passphrase = "passphrase"      # Passphrase for encrypted keys (optional)
port = 22                          # SSH port (default: 22)
sudo_password = "sudo_pass"        # Password for sudo operations
alias = "shortname"                # Friendly name for quick access
description = "Server description" # Human-readable description
host_key_policy = "accept-new"     # Host-key checking: accept-new | strict | off (optional)
host_key_fingerprint = "SHA256:..." # Pin the host's key (optional)
```

**Note:** At least one of `password` or `keyfile` must be provided. A section name
that contains a dot (any hostname or IP address) must be quoted:
`["admin@server.example.com"]`. `ssh_conn_add_host` writes it that way for you.

## Authentication Methods

### Password Authentication
Traditional password-based login:

```toml
["admin@server.example.com"]
password = "mypassword"
port = 22
```

### Key-Based Authentication
Using an SSH private key (recommended):

```toml
["deploy@server.example.com"]
keyfile = "~/.ssh/id_ed25519"
port = 22
```

### Key with Passphrase
For encrypted private keys:

```toml
["admin@secure.example.com"]
keyfile = "~/.ssh/id_rsa"
key_passphrase = "my_key_passphrase"
port = 22
```

### Both Methods (Key Preferred)
Key authentication is attempted first, with password as fallback:

```toml
["ops@server.example.com"]
keyfile = "~/.ssh/id_rsa"
password = "fallback_password"
port = 22
```

## Configuration Fields

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `password` | No* | - | SSH password for authentication |
| `keyfile` | No* | - | Path to SSH private key file |
| `key_passphrase` | No | - | Passphrase for encrypted SSH keys |
| `port` | No | 22 | SSH port number. Optional since 1.7.0 - earlier versions skipped a host without it |
| `sudo_password` | No | None | Password for sudo operations. The login `password` is never used for sudo (it was up to 1.7.x): without this field, `use_sudo` works only where sudo needs no password |
| `alias` | No | - | Short name for quick connection |
| `description` | No | - | Human-readable server description |
| `host_key_policy` | No | `accept-new` | How the host's SSH key is verified - see [Host Key Verification](#host-key-verification) |
| `host_key_fingerprint` | No | - | Pinned host key, `SHA256:...` as printed by `ssh-keygen -lf` |

*At least one of `password` or `keyfile` must be provided.

## Example Configuration

```toml
# Development server (password auth)
["developer@dev.example.com"]
password = "devpass123"
port = 22
alias = "dev"
description = "Development environment"

# Production server (key auth with sudo password)
["admin@prod.example.com"]
keyfile = "~/.ssh/prod_key"
sudo_password = "sudoPassword"
port = 2222
alias = "prod"
description = "Production web server"

# Staging server (key with passphrase)
["deploy@staging.example.com"]
keyfile = "~/.ssh/staging_ed25519"
key_passphrase = "staging_passphrase"
alias = "staging"
description = "Staging environment for testing"

# CI/CD deployment (key auth, passwordless sudo on server)
["deploy@ci.example.com"]
keyfile = "~/.ssh/ci_deploy_key"
port = 22
alias = "ci"
description = "CI/CD deployment target"
```

## Connecting to Hosts

### By Full Key
```
ssh_conn_connect(host="admin@prod.example.com")
```

### By Alias
```
ssh_conn_connect(host="prod")
```

Both methods work interchangeably. The server first checks if the identifier matches a `user@host` key, then searches by alias.

Connecting does not close other connections: several hosts can be connected at the
same time (at most 8). After connecting, pass the same alias or key as `host` on every
tool call for that machine, for example `ssh_cmd_run(host="prod", command="uptime")`.
The connect result's `use_as_host` field is the value to use. See
[Working with Several Hosts](35-multiple-hosts.md).

**Tip:** If a host is reachable both directly (its own configured alias) and indirectly
by SSH'ing through another host, prefer connecting via its direct alias when one exists.
Nesting SSH through an intermediate host adds an extra hop where key/password mismatches
can surface confusingly (auth errors that look like they belong to the wrong host), even
when the direct alias works fine.

## Listing Configured Hosts

Use `ssh_host_list()` to view all configured hosts:

```json
{
  "hosts": [
    {
      "key": "developer@dev.example.com",
      "alias": "dev",
      "description": "Development environment"
    },
    {
      "key": "admin@prod.example.com",
      "alias": "prod",
      "description": "Production web server",
      "host_key_policy": "strict"
    }
  ],
  "config_path": "/home/user/.mcp_ssh_hosts.toml"
}
```

Only the key, alias, description and host-key settings are returned - never a
password, sudo password, key passphrase, or even whether one is set.

## Adding Hosts at Runtime

Hosts can be added programmatically without editing the config file:

### With Password
```
ssh_conn_add_host(
    host="server.example.com",
    user="admin",
    password="password123",
    port=22,
    sudo_password="sudopass",
    alias="myserver",
    description="My new server"
)
```

### With SSH Key
```
ssh_conn_add_host(
    host="server.example.com",
    user="deploy",
    keyfile="~/.ssh/deploy_key",
    port=22,
    alias="deploy-server",
    description="Deployment server"
)
```

### With Encrypted Key
```
ssh_conn_add_host(
    host="secure.example.com",
    user="admin",
    keyfile="~/.ssh/id_rsa",
    key_passphrase="my_passphrase",
    sudo_password="sudopass",
    port=22
)
```

This saves the host to the configuration file for future use. `host_key_policy` and
`host_key_fingerprint` can be passed too - see [Host Key Verification](#host-key-verification).

A password passed to `ssh_conn_add_host` or `ssh_host_update` goes through the AI
model. If you'd rather it didn't, add the host to the file yourself.

## Removing Hosts

```
ssh_host_remove(host="admin@server.example.com")
ssh_host_remove(host="myserver")
```

`ssh_host_remove` takes the `user@host` key or the alias (`ssh_host_list` shows both).
Removing a host from the file does not close a connection to it that is already open;
close that with `ssh_host_disconnect(host=...)`.

## Updating Hosts

To change a field on an existing host (rotate a password, change the port, add a
description) without losing every other field, use `ssh_host_update` rather than
removing and re-adding. Only the fields you pass are changed; pass an empty string
`""` to explicitly clear a field (e.g. dropping a password when switching a host to
key-only auth):

```
ssh_host_update(host="admin@server.example.com", password="new_password123")
ssh_host_update(host="myserver", port=2222, description="Moved to new port")
ssh_host_update(host="myserver", password="", keyfile="~/.ssh/id_ed25519")
```

On `ssh_conn_connect`, `ssh_host_update` and `ssh_host_remove` the parameter is called
`host` since 2.0.0 (see [Upgrading from 1.x to 2.0](90-upgrading.md)). Note the difference to `ssh_conn_add_host`,
where `host` is the hostname or IP address of the new entry. A change made with
`ssh_host_update` applies to the next connect; a connection that is already open keeps
the settings it was opened with.

## Using an Alternate Host List

By default, every host tool (`ssh_host_list`, `ssh_conn_connect`,
`ssh_conn_add_host`, `ssh_host_update`, `ssh_host_remove`) operates against the
single config file the server resolved at startup (see File Locations above). If you
maintain more than one host list - e.g. separate files per project or environment -
use `ssh_host_use_config` to point all of these tools at a different file for the
rest of the session, without restarting the server or merging everything into one
file:

```
ssh_host_use_config(config_path="~/projects/client-a/hosts.toml")
# ssh_host_list, ssh_conn_connect, etc. now all use client-a/hosts.toml

ssh_host_use_config()  # or config_path=""
# back to the server's default config file
```

The alternate file must already exist and be valid host configuration TOML - unlike
the server's own default file, this does not auto-create a missing path (an
LLM-supplied typo in a path should fail loudly, not silently create a stray file).
`ssh_host_list`'s response always includes `config_path`, so it's easy to confirm
which file is currently active before running `ssh_conn_add_host`/`ssh_host_update`/
`ssh_host_remove`.

This is a session-wide switch, not a per-call argument - it stays in effect for
every subsequent host tool call until you switch again or the server restarts. It's
independent of the open SSH connections (`ssh_conn_connect`/`ssh_host_disconnect`),
which are unaffected by switching config files.

## Sudo Operations

`use_sudo=True` needs one of two things on a host, whether you log in with a password
or a key:

1. **A `sudo_password`** in the host's entry
2. **Passwordless sudo** on the server (NOPASSWD in sudoers)

The login `password` is never used for sudo. Up to 1.7.x it was, when a host had no
`sudo_password`; since 2.0.0 a host gets sudo with a password only if its entry says
so. If your sudo password is your login password, write it in both fields:

```toml
["admin@192.168.1.100"]
password = "secret"
sudo_password = "secret"
```

If neither is available, the tool returns `sudo_required` and runs nothing; the message
says what to add. `ssh_conn_verify_sudo(host=...)` tells you which of the two works on
a connected host, and reports `usable_now: false` when sudo needs a password and the
host has none configured, or sudo rejected the configured one. A `sudo_password` set with `ssh_host_update` applies to an
open connection from its next command.

Passwordless sudo is always tried first. When a password is needed, it is sent to
`sudo` over the SSH channel's input - it is never part of the command line, so it
doesn't show up in the host's process list or in the server's log.

```toml
# Key auth with explicit sudo password
["admin@server.example.com"]
keyfile = "~/.ssh/id_rsa"
sudo_password = "sudo_password_here"
port = 22

# Key auth with passwordless sudo configured on server
["deploy@server.example.com"]
keyfile = "~/.ssh/deploy_key"
port = 22
# No sudo_password needed if server has NOPASSWD configured
```

## Host Key Verification

Since 1.7.0 every connection checks the host's SSH key (earlier versions accepted any
key, which let a man-in-the-middle impersonate a host). Each host has a
`host_key_policy`:

| Policy | Unknown host | Known host, same key | Known host, different key |
|--------|--------------|----------------------|---------------------------|
| `accept-new` (default) | Accepted, key recorded | Accepted | **Refused** |
| `strict` | **Refused** | Accepted | **Refused** |
| `off` (unsafe) | Accepted | Accepted | Accepted |

- Known keys come from `~/.ssh/known_hosts` (read only - the server never writes to
  it) and the server's own `~/.mcp_ssh_known_hosts`, which is where `accept-new`
  records new keys (mode `0600`). Hosts on a port other than 22 are stored as
  `[host]:port`, the same as OpenSSH.
- `host_key_fingerprint = "SHA256:..."` pins a host's key: the connection is refused
  if the host presents anything else, whatever the policy. A pinned host doesn't need
  to be in any known-hosts file, even with `strict`. Get the fingerprint on the host
  itself: `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`.
- A refusal says which key the host presented and which was expected. If it isn't
  expected, don't connect until you know why. If it is (host reinstalled, keys
  regenerated), the fix depends on which check refused:
    - **the key changed** (it differs from the one in a known-hosts file): delete the
      host's line from `~/.mcp_ssh_known_hosts` (or `~/.ssh/known_hosts`), or pin the
      new key with `ssh_host_update`;
    - **the key doesn't match the pin**: replace the pin with `ssh_host_update
      host_key_fingerprint="SHA256:..."`, or clear it with an empty string. Editing a
      known-hosts file doesn't help, because a pin is checked whatever those files say.

```toml
["admin@critical.example.com"]
keyfile = "~/.ssh/id_ed25519"
port = 22
host_key_policy = "strict"
host_key_fingerprint = "SHA256:47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU"
```

Two environment variables change the defaults for the whole server:

| Variable | Effect |
|----------|--------|
| `MCP_SSH_HOST_KEY_POLICY` | Default policy for hosts that don't set one (`accept-new`, `strict` or `off`) |
| `MCP_SSH_KNOWN_HOSTS` | Path of the server's own known-hosts file (default `~/.mcp_ssh_known_hosts`) |

## Security Best Practices

### File Permissions

Set strict permissions on your config file:

```bash
# Linux/macOS
chmod 600 ~/.mcp_ssh_hosts.toml

# Windows (PowerShell)
icacls $env:USERPROFILE\.mcp_ssh_hosts.toml /inheritance:r /grant:r "$($env:USERNAME):(R,W)"
```

The server also sets these permissions itself (`0o600`) whenever it creates or
updates the file, so this is a defense-in-depth step, not something you need to
maintain manually.

### Never Read the Config File Directly

Every host's password, sudo password, and key passphrase is stored here in
**plaintext** - that's the whole reason `ssh_host_list`, `ssh_conn_add_host`,
`ssh_host_update`, and `ssh_host_remove` exist as dedicated tools instead of asking
callers to edit the file themselves. None of these four tools ever return a stored
credential back out. If you're driving this server through an LLM agent, make sure
it's instructed to use these tools rather than reading/parsing
`~/.mcp_ssh_hosts.toml` directly (e.g. via a generic file-read or shell tool) - doing
so would expose every configured host's credentials to the LLM at once, not just the
one host it actually needed.

### General Security

1. **Prefer SSH keys** over passwords for authentication
2. **Use passphrases** on SSH keys for additional security
3. **Never commit** the config file to version control
4. **Add to .gitignore**: `mcp_ssh_hosts.toml` and `.mcp_ssh_hosts.toml`
5. **Use unique credentials** per host when possible
6. **Restrict key permissions**: `chmod 600 ~/.ssh/id_rsa`

### Example .gitignore Entry

```gitignore
# SSH host configurations (contain credentials)
mcp_ssh_hosts.toml
.mcp_ssh_hosts.toml
*.mcp_ssh_hosts.toml
```

## Command Line Usage

```bash
# Use custom config location
cygnus-ssh-mcp --config /path/to/custom_hosts.toml

# Default locations are checked automatically
cygnus-ssh-mcp
```

The host file is the only way to tell the server about a host - there are no
`--host`/`--password` command-line options, so credentials never appear in your MCP
client's configuration or in a process list.

## Reloading Configuration

No reload step is needed. Host configuration is read fresh from the TOML file on
every access (`ssh_conn_connect`, `ssh_host_list`, etc.) - there is no in-memory
cache to invalidate. Edit the config file while the server is running and the
next call will see the change.

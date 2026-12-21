# Security Policy

## Supported versions

| Version | Supported |
|---------|-----------|
| 1.7.x   | Yes       |
| < 1.7   | No - please upgrade |

## Reporting a vulnerability

Please report security issues **privately** through GitHub's private vulnerability
reporting: open the repository's **Security** tab and choose **Report a vulnerability**.
Don't open a public issue for a security problem.

Include what you found, the version, the target platform, and steps to reproduce if
you have them. You'll get an acknowledgement within 7 days and a status update at
least every 14 days until it's resolved. Fixes are released as a patch version and
noted in the [CHANGELOG](CHANGELOG.md).

## Threat model

cygnus-ssh-mcp is an MCP server that lets an AI agent work on remote machines over SSH.
Know what that means before you configure it:

- **It gives the agent a shell on every configured host**, and root too wherever
  `use_sudo` works. `ssh_cmd_run` and `ssh_task_launch` run any command the agent
  writes. There's no command allowlist or approval gate in the server itself; rely
  on your MCP client's tool-approval prompts (the tools carry MCP annotations -
  `readOnlyHint`, `destructiveHint` - so clients can tell reading from changing)
  and on least privilege on the hosts (below).
- **Treat everything a tool returns as untrusted input.** Files, logs and command
  output on a remote host can contain text written to steer an AI agent (prompt
  injection). An agent that reads such text and then acts with sudo can do real
  damage. Don't give an agent hosts or privileges it doesn't need for the task.
- **The host configuration file stores secrets in plaintext.** `~/.mcp_ssh_hosts.toml`
  (or `./mcp_ssh_hosts.toml`) holds each host's password, sudo password and key
  passphrase. The server creates it with mode `0600`; keep it that way. The host
  tools (`ssh_host_list`, `ssh_conn_add_host`, `ssh_host_update`, ...) never return a
  stored secret, but a password the agent passes *to* `ssh_conn_add_host` or
  `ssh_host_update` passes through the model. Prefer SSH keys, and prefer adding
  hosts to the file yourself.
- **How the sudo password travels.** It is written to `sudo`'s input over the
  encrypted SSH channel. It is not part of the command line, so other users on the
  host can't read it from the process list, and it isn't in the server's log.
  Versions before 1.7.0 put it in the command line: on a host shared with users you
  don't trust, or if old server logs were kept (Claude Desktop saves them to
  `mcp-server-<name>.log`), treat a sudo password used with those versions as
  exposed - change it and delete the old logs. A background task started with
  `use_sudo` keeps the password in a launcher script (mode `0700`, in `/tmp`, removed
  as soon as the task has started) and in that launcher's environment, both readable
  only by the login user and root.
- **Sudo password fallback.** If a host has a `password` but no `sudo_password`, the
  login password is also used for sudo. Set `sudo_password` explicitly, or use a key
  and passwordless sudo scoped to what's needed. (A later release will make the fallback opt-in.)
- **Host keys are verified** (since 1.7.0). By default the first connection to a host
  records its key in `~/.mcp_ssh_known_hosts` and later connections refuse a
  different key (`host_key_policy = "accept-new"`). Use `"strict"` to allow only hosts
  already in `~/.ssh/known_hosts`/`~/.mcp_ssh_known_hosts`, or pin a key with
  `host_key_fingerprint`. `"off"` disables checking and is unsafe.
- **Local files on the machine running the server.** `ssh_file_transfer` and
  `ssh_dir_transfer` read and write local paths the agent chooses, with the
  permissions of the user running the server. Archive extraction refuses members that
  would land outside the destination directory.
- **Command history and output** are kept in memory for the session
  (`ssh_cmd_history`, `ssh_cmd_output`) and are visible to the agent. Every command
  is also written to the server's log (standard error, which Claude Desktop saves to
  a file). Don't put secrets on command lines; use files the agent doesn't read, or
  environment set up on the host.

## Recommended setup

- Connect as a **dedicated, non-root user** on each host.
- Give it **scoped sudo** (specific commands in `/etc/sudoers.d/`) rather than full sudo,
  or no sudo at all if the work doesn't need it.
- Use a **dedicated SSH key** for the agent, not your personal key, so it can be revoked
  on its own.
- Keep `host_key_policy` at the default or `strict`; pin keys for important hosts.
- Only configure the hosts the agent actually needs.

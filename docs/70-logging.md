# Logging

## What the Server Does

The server writes its log to **standard error**, at `INFO` level, one line per event:

```
2026-12-20 12:59:18,481 - SSH_MCP_Server - INFO - Logging configured
```

That's all there is to it. There is no log file of its own, no rotation, and nothing
to configure: no command-line option and no environment variable changes the log
level or the destination. (Earlier versions of these docs listed a `LOG_LEVEL`
variable; the server never read it.)

Standard output is reserved for the MCP protocol itself, which is why the log goes
to standard error.

## Where the Log Ends Up

It depends on the MCP client that starts the server, because the client owns the
server's standard error.

**Claude Desktop** saves it to a file per server, named after the key you used under
`mcpServers` in `claude_desktop_config.json` (`ssh` in the examples in these docs):

| System | Log file |
|--------|----------|
| Windows | `%APPDATA%\Claude\logs\mcp-server-ssh.log` |
| macOS | `~/Library/Logs/Claude/mcp-server-ssh.log` |

**Claude Code** and other clients: check the client's own documentation; many only
show a server's standard error in a debug or verbose mode.

**Run by hand** (to see why the server won't start): the log appears in the terminal.

```bash
cygnus-ssh-mcp --config ~/.mcp_ssh_hosts.toml
```

The server then waits for MCP messages on standard input; stop it with Ctrl+C.

To keep your own copy, redirect standard error in a small wrapper script and point
your client at the wrapper:

```bash
#!/bin/sh
exec cygnus-ssh-mcp --config ~/.mcp_ssh_hosts.toml 2>> ~/cygnus-ssh-mcp.log
```

## What's in the Log

- Startup: the server instance, the hosts file in use, the limits in effect
- Connections: which host, the detected OS, the capability probe's result,
  host-key decisions (a new key recorded, a changed key refused)
- **Every command the server runs on a host** - the ones you ask for with
  `ssh_cmd_run`, and the ones the other tools run internally - with its PID and
  how it ended
- Hand-offs, timeouts, kills, lost connections
- Warnings and errors, including problems in the hosts file (a host that was
  skipped, a syntax error)

## What's Not in the Log

- **Passwords, sudo passwords and key passphrases.** The server never logs them, and
  the sudo password is sent to `sudo` over the SSH channel's input rather than in
  the command, so it isn't in the logged command either.
  (Before 1.7.0 the sudo password did appear in the log line of a `use_sudo`
  command. If you ran earlier versions with a sudo password, delete the old log
  files or treat that password as exposed.)
- File contents passed to `ssh_file_write`. (The line-edit tools do log the lines
  they insert or replace.)
- Command output.

Commands themselves are logged as written. A secret you put on a command line
(`mysql -pSECRET ...`, `curl -H "Authorization: ..."`) ends up in the log, in the
session's command history, and in the host's process list. Keep secrets in files or
environment set up on the host instead.

## Troubleshooting With the Log

| Symptom | Look for |
|---------|----------|
| Tools don't appear in the client | A Python traceback at the very start, or no log file at all (the client couldn't start the command - see [Claude Desktop Setup](80-claude-desktop.md#troubleshooting)) |
| A host is missing from `ssh_host_list` | `Skipping malformed configuration for '...'` or `Failed to parse TOML configuration file` |
| Connection refused for a known host | A host-key message naming the expected and the presented fingerprint |
| A command "hangs" | The `Executing command:` line, then whether a hand-off or timeout line follows |

## Log Files Grow

These files hold a record of everything the agent ran on your hosts, so treat them
as sensitive. Don't count on the client to trim them: check their size now and then,
and delete or archive old ones.

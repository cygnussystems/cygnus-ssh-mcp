# SSH MCP Server Tools Reference

This document provides a complete reference for all tools available in the SSH MCP Server.

## Tool Naming Convention

All tools follow a consistent naming pattern: `ssh_{category}_{action}`

| Prefix | Category |
|--------|----------|
| `ssh_conn_*` | Connection management |
| `ssh_host_*` | Host configuration |
| `ssh_cmd_*` | Command execution |
| `ssh_task_*` | Background tasks |
| `ssh_file_*` | File operations |
| `ssh_dir_*` | Directory operations |
| `ssh_archive_*` | Archive operations |

Plus `list_tools`, which returns every tool's name and description.

## Behaviour Shared by All Tools

- **Several connections, and a host on every call.** Connections stay open side by
  side (up to 8), and every tool that acts on a remote machine takes `host`. See
  [The `host` Parameter](#the-host-parameter) below.
- **No call blocks for long.** A tool that isn't finished after the wait cap (50s by
  default) returns `{"status": "in_progress", "handle_id": ...}` and keeps working.
  Poll it with `ssh_cmd_check_status(handle_id=...)`, which returns `running`, then
  `completed` with the tool's normal `result`, or `failed` with an `error`. See
  [Long-Running Tools](50-command-execution.md#long-running-tools-archives-transfers-searches).
- **One operation at a time per host.** While one is running on a host, starting
  another on the same host returns a `busy` error naming the running handle. Other
  hosts are not affected, and status tools always answer.
- **A lost connection is reported as such, and affects only its host.** The failing
  call returns a `CONNECTION_LOST` error naming the host; reconnect with
  `ssh_conn_connect(host=...)`, and check whether a change took effect before
  repeating it. The other connections stay open.

### The `host` Parameter

Since 2.0.0 the server keeps several connections open and has no "current" host. Every
tool that acts on a remote machine therefore has a required first parameter `host`:
the alias or `user@host` key of the host, as given to `ssh_conn_connect`. The host
must have been connected with `ssh_conn_connect` first: nothing connects
automatically. A call without `host`, to an unknown host, or to a host that is not
connected fails with a message that lists the open connections, and nothing runs.
See [Working with Several Hosts](35-multiple-hosts.md) for the details and the error
texts.

| `host` is... | Tools |
|--------------|-------|
| Required: a connected host | `ssh_conn_is_connected`, `ssh_conn_host_info`, `ssh_conn_verify_sudo`, `ssh_cmd_run`, all `ssh_task_*`, `ssh_file_*`, `ssh_dir_*` and `ssh_archive_*` tools |
| Required: a configured host | `ssh_conn_connect`, `ssh_host_update`, `ssh_host_remove` |
| Optional: omitted means all open connections | `ssh_conn_status`, `ssh_host_disconnect`, `ssh_cmd_history`, `ssh_cmd_clear_history` |
| Not a parameter | `list_tools`, `ssh_host_list`, `ssh_host_use_config`, and `ssh_cmd_check_status`, `ssh_cmd_output`, `ssh_cmd_kill` (these three find the host from the `handle_id`, which is unique across all connections) |

On `ssh_conn_add_host`, `host` is something else: the hostname or IP address of the
new entry.

Every remote tool's dictionary result has **`ran_on`**: the host the call ran on
(its alias, or its `user@host` key if it has no alias). Tools that return a plain list
(`ssh_dir_list_files_basic`, `ssh_cmd_output`, ...) have no such field.

---

## Tool Annotations

Every tool publishes MCP annotations (since 1.7.0) so clients can tell reading from
changing - for example, to skip confirmation for read-only tools and ask before
destructive ones. The full table is in `src/cygnus_ssh_mcp/tool_annotations.py`.

| Class | `readOnlyHint` | `destructiveHint` | Tools |
|-------|----------------|-------------------|-------|
| Read-only | `true` | - | `list_tools`, `ssh_cmd_check_status`, `ssh_cmd_history`, `ssh_cmd_output`, `ssh_conn_host_info`, `ssh_conn_is_connected`, `ssh_conn_status`, `ssh_conn_verify_sudo`, `ssh_dir_calc_size`, `ssh_dir_list_advanced`, `ssh_dir_list_files_basic`, `ssh_dir_search_files_content`, `ssh_dir_search_glob`, `ssh_file_find_lines_with_pattern`, `ssh_file_get_context_around_line`, `ssh_file_read`, `ssh_file_stat`, `ssh_host_list`, `ssh_task_status` |
| Additive | `false` | `false` | `ssh_archive_create`, `ssh_cmd_clear_history`, `ssh_conn_add_host`, `ssh_conn_connect`, `ssh_dir_mkdir`, `ssh_host_disconnect`, `ssh_host_use_config` |
| Destructive | `false` | `true` | `ssh_archive_extract`, `ssh_cmd_kill`, `ssh_cmd_run`, `ssh_dir_batch_delete_files`, `ssh_dir_copy`, `ssh_dir_delete`, `ssh_dir_remove`, `ssh_dir_transfer`, `ssh_file_copy`, `ssh_file_delete_line_by_content`, `ssh_file_insert_lines_after_match`, `ssh_file_move`, `ssh_file_replace_line`, `ssh_file_replace_line_multi`, `ssh_file_transfer`, `ssh_file_write`, `ssh_host_remove`, `ssh_host_update`, `ssh_task_kill`, `ssh_task_launch` |

`openWorldHint` is `false` only for the tools that touch nothing but this server's own
host configuration or session state (`ssh_host_list`, `ssh_host_update`,
`ssh_host_remove`, `ssh_host_use_config`, `ssh_conn_add_host`, `ssh_cmd_clear_history`,
`list_tools`). `ssh_cmd_run` and `ssh_task_launch` are marked destructive because they
run whatever command they're given, even though most commands only read.

---

## Tool Groups

By default the server offers all 46 tools. A client that loads every tool description
up front can start it with fewer (since 2.0.0): `--tools` or the environment variable
`MCP_SSH_TOOLS` takes `all` (the default) or a comma-separated list of groups. `core`
is always on, whatever the list says.

| Group | Tools | What is in it |
|-------|-------|---------------|
| `core` (always on) | 20 | `list_tools`, all `ssh_conn_*` and `ssh_host_*` tools, `ssh_cmd_run`, `ssh_cmd_check_status`, `ssh_cmd_output`, `ssh_cmd_kill`, all `ssh_task_*` tools, `ssh_file_transfer` |
| `history` | 2 | `ssh_cmd_history`, `ssh_cmd_clear_history` |
| `files` | 11 | Every `ssh_file_*` tool except `ssh_file_transfer` |
| `dirs` | 11 | Every `ssh_dir_*` tool, including `ssh_dir_transfer` |
| `archives` | 2 | `ssh_archive_create`, `ssh_archive_extract` |

`--tools core,files` offers 31 tools. A tool that is left out is not registered at
all: it does not appear in the client's tool list or in `list_tools`. An unknown group
name stops the server at startup with a message naming the valid groups. See
[Claude Desktop Setup](80-claude-desktop.md#choosing-which-tools-are-offered) for a
configuration example.

---

## Connection Management (`ssh_conn_*`)

### ssh_conn_is_connected
Check whether there's a **working** SSH connection to `host`: a real round trip to the host
(normally a few milliseconds, at most ~5s), not just a cached flag. A connection that died
while idle is detected, dropped and reported as `false`; reconnect with `ssh_conn_connect`.
A host that was never connected, or that isn't configured, is `false` too.

Connections send SSH keepalives every 30s. When any call fails because the connection is
gone, the server confirms the link is dead, drops it, and returns a `CONNECTION_LOST` error
(`error_type: "connection_lost"` in dict responses) that names the host, says to reconnect,
and warns to check whether a side-effecting call took effect before re-running it. The
other open connections are not affected. Later calls to that host say "Not connected to
<host>: nothing was run. ... (Its previous connection was lost at ...)".

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |

**Returns:** `bool` - True if the connection works. `ssh_conn_status()` lists all open
connections (from local state, without a round trip).

---

### ssh_conn_connect
Open an SSH connection to a configured host. Connections to other hosts **stay open**:
connect to each host you need once, then pass `host` on every other tool call to say
which one it is for. Nothing can run on a host before it has been connected here.

Connecting to a host that is already connected (and alive) returns its information
again with `already_connected: true`; it does not reconnect. At most 8 connections are
open at a time; a ninth connect fails and says to close one with
`ssh_host_disconnect(host=...)` first. Connects take turns: a second connect while one
is still in progress returns `busy`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Alias or `user@host` key of a configured host (see `ssh_host_list`) |

**Returns:** Connection status dictionary, including `connected_to` (the `user@host`
key), `use_as_host` (what to pass as `host` on every other call for this machine: the
alias if there is one, else the key), `already_connected`, `open_connections` (what to
pass as `host` for each open connection) and `system` (OS, user, hostname,
memory in MB, disk). For Linux-class and `flex` hosts it also has `capabilities`
(which shell tools and features were confirmed - including `sftp`, see
[Alternate Platforms](26-alternate-platforms.md#sftp)) and `capability_warnings`
for anything missing.

---

### ssh_conn_add_host
Add a host configuration. Fails if the host already exists. Requires either
`password` or `keyfile` (or both).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Hostname or IP address |
| `user` | str | Yes | - | SSH username |
| `password` | str | No | None | SSH password (required unless `keyfile` is given) |
| `port` | int | No | 22 | SSH port |
| `sudo_password` | str | No | None | Sudo password. The login password is never used for sudo |
| `alias` | str | No | None | Short name for quick access |
| `description` | str | No | None | Human-readable description |
| `keyfile` | str | No | None | Path to SSH private key (required unless `password` is given) |
| `key_passphrase` | str | No | None | Passphrase for an encrypted key |
| `host_key_policy` | str | No | None | Host-key checking: `accept-new` (default), `strict` or `off` - see [Host Key Verification](30-host-configuration.md#host-key-verification) |
| `host_key_fingerprint` | str | No | None | Pinned host key, `SHA256:...` as printed by `ssh-keygen -lf`; a different key is refused |

**Returns:** Operation status dictionary

---

### ssh_conn_status
Which SSH connections are open. Without `host`: the list of open connections; use it
whenever you are unsure what is connected or what to pass as `host`. With `host`: that
connection's user, working directory and OS type (one round trip to the host).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | No | None | A connected host (alias or `user@host` key) for its details. Omit to list every open connection |

**Returns:**

- Without `host`: `{'connections': [{'host', 'key', 'alias', 'user', 'address', 'os_type', 'connected_since', 'busy'}, ...], 'count'}`.
  `host` is the value to pass as `host`; `busy` is the tool running an operation
  there, or `null`. The list comes from local state: `ssh_conn_is_connected(host)`
  checks that a connection really works.
- With `host`: `{'user', 'host', 'os_type', 'current_directory', 'connected': true, 'ran_on'}`;
  an error if that host is not connected.

---

### ssh_conn_host_info
Get detailed system information from connected host.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |

**Returns:** Dictionary with CPU, memory, disk, network, and OS information

---

### ssh_conn_verify_sudo
Check if sudo access is available.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |

**Returns:** Dictionary with `available`, `passwordless`, `requires_password` keys

---

## Host Configuration (`ssh_host_*`)

### ssh_host_use_config
Switch which host configuration TOML file all `ssh_host_*`/`ssh_conn_add_host`
tools operate against, for the rest of the session (not just one call): one host
config file is active at a time. Switching files does not affect the SSH connections
that are open. The alternate file must already exist (this
does not auto-create a missing file, unlike the server's own default config file).
Omit `config_path` to switch back to the default.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `config_path` | str | No | None | Path to an alternate host config TOML file. Omit/`""` to revert to the default |

**Returns:** `{'status': 'success'/'error', 'message'?, 'config_path'?, 'is_default'?, 'host_count'?, 'error'?}`

---

### ssh_host_list
List all configured hosts from whichever config file is currently active. Never
contains passwords, sudo passwords, or key passphrases - this is the only correct
way to see what's configured; never read the host config TOML file directly.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| (none) | - | - | - | - |

**Returns:** `{'hosts': [{'key', 'alias'?, 'description'?, 'host_key_policy'?, 'host_key_fingerprint'?}, ...], 'config_path'}`

---

### ssh_host_update
Change one or more fields on an existing host (rotate a password, change the port,
etc.) without needing to read or hand-edit the config file. Only the fields you pass
are changed; pass an empty string `""` to explicitly clear a field. Prefer this over
`ssh_host_remove` + `ssh_conn_add_host`, which loses every field you don't
explicitly resupply.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Alias or `user@host` key of the configured host to update |
| `password` | str | No | None | New password. Omit to keep unchanged, `""` to clear |
| `port` | int | No | None | New SSH port. Omit to keep unchanged |
| `sudo_password` | str | No | None | New sudo password. Omit to keep unchanged, `""` to clear |
| `alias` | str | No | None | New alias. Omit to keep unchanged, `""` to clear |
| `description` | str | No | None | New description. Omit to keep unchanged, `""` to clear |
| `keyfile` | str | No | None | New SSH key path. Omit to keep unchanged, `""` to clear |
| `key_passphrase` | str | No | None | New key passphrase. Omit to keep unchanged, `""` to clear |
| `host_key_policy` | str | No | None | New host-key policy: `accept-new`, `strict` or `off`; `""` to clear - see [Host Key Verification](30-host-configuration.md#host-key-verification) |
| `host_key_fingerprint` | str | No | None | New pinned host key, `SHA256:...` as printed by `ssh-keygen -lf`; `""` removes the pin |

**Returns:** Operation status dictionary, including `updated_fields` (list of fields
actually changed)

---

### ssh_host_remove
Remove a host from configuration.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | The configured host to remove: its `user@host` key or its alias |

**Returns:** Operation status dictionary

---

### ssh_host_disconnect
Close the SSH connection to one host, or to all hosts when `host` is omitted. Other
connections stay open. A command still running on a closed connection keeps running on
the host, but its output is no longer collected.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | No | None | The connected host to disconnect (alias or `user@host` key). Omit to close **all** open connections |

**Returns:** `{'status': 'success', 'was_connected', 'disconnected_from': [...], 'still_open': [...], 'message'}`.
`disconnected_from` and `still_open` are lists of host names (what to pass as `host`).
`was_connected` is `false` when there was nothing to close, which includes a configured
host that is not connected. `{'status': 'error', 'error', 'still_open'}` if `host` is
unknown.

---

## Command Execution (`ssh_cmd_*`)

### ssh_cmd_run
Execute a command on the remote host and block until it completes, an `io_timeout`
(silence), a `wait_timeout` (elapsed cap), or a `runtime_timeout` (hard cap) occurs.
`io_timeout`/`wait_timeout` never kill the remote command - monitoring hands off to
a background thread instead, so the command keeps running and
`ssh_cmd_check_status`/`ssh_cmd_output`/`ssh_cmd_kill` all still work on it
afterward. Only `runtime_timeout` ever kills. See
[50-command-execution.md](50-command-execution.md) for full timeout semantics.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `command` | str | Yes | - | Command to execute |
| `io_timeout` | float | No | 60.0 | Inactivity (silence) timeout in seconds - does NOT kill the remote command |
| `wait_timeout` | float | No | None | Total elapsed wait in seconds, regardless of output activity - does NOT kill the remote command, same handoff as `io_timeout`. Clamped to the server's per-call wait cap (default 50s, `--max-wait`/`MCP_SSH_MAX_WAIT`), in which case the response has `wait_capped: true` and `requested_wait_timeout` |
| `runtime_timeout` | float | No | None | Total wall-clock cap in seconds - DOES attempt to kill the remote command |
| `use_sudo` | bool | No | False | Run with sudo privileges |
| `cwd` | str | No | None | Run this call in this directory (Linux/macOS only). Not remembered between calls; fails closed if the directory doesn't exist |

**Returns:** Dictionary with `status`, `output` (stdout), `stderr`, `exit_code`, `handle_id` (pass it to `ssh_cmd_check_status`/`ssh_cmd_output`/`ssh_cmd_kill`; also returned as `id`, same value), `pid`, `cwd`, timestamps. `output`/`stderr` are always separate, never interleaved - a command that succeeds can still have written to `stderr` (warnings, progress meters), so check it even on `status='success'`. Each stream is returned inline up to its last ~32 KB; `output_truncated` / `stderr_truncated` are always present, and when true the response adds line counts and an `output_note` explaining how to page the rest with `ssh_cmd_output(start_line=...)` (see [Command Execution](50-command-execution.md#output-management)).

**Status values:** `success`, `command_failed`, `cwd_not_found`, `io_timeout`, `wait_timeout`, `runtime_timeout`, `sudo_required`, `busy`, `error`

A single call never blocks longer than the wait cap (default 50s), because many MCP clients abort tool calls at 60s and the handoff would be lost. See [Command Execution](50-command-execution.md#timeout-management).

---

### ssh_cmd_check_status
Wait, then check the status of a command started with `ssh_cmd_run`, or of a tool call
that answered `in_progress`. It takes no `host`: a handle ID is unique across all
connections, so the server finds the host from it.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `handle_id` | int | Yes | - | Handle ID: the `handle_id` field from `ssh_cmd_run`'s response, or from an `in_progress` response |
| `wait_seconds` | float | No | 5.0 | Seconds to wait before checking (ends early when an operation finishes). Clamped to the per-call wait cap (default 50s); `waited_seconds` in the response shows the wait actually applied. Short waits (1-10s) with repeated polling work best. |

**Returns:** Dictionary with `status`, `exit_code`, `pid`, output metadata and `ran_on`.
For an operation handle (from an `in_progress` response): `status` is `running`,
`completed` (with `result`, the tool's normal response) or `failed` (with `error`).

**Status values:** `completed` (finished, `exit_code` populated - including a command
that survived an `io_timeout`/`wait_timeout`, since background monitoring keeps watching
for the real exit code), `running` (still being actively monitored, including a
backgrounded command that isn't done yet), `killed` (the remote process was confirmed
terminated - e.g. `runtime_timeout` killed it, or a prior `ssh_cmd_kill` call found it
already gone; `exit_code` is not known, but treat this as terminal, same as `completed`),
`completed_exit_code_unknown` (rare fallback - monitoring stopped without a confirmed exit
code, e.g. an unexpected error, but a live check now confirms the remote process is no
longer running - terminal, but the real exit code was never observed and cannot be
recovered), `unknown_still_running` (rare fallback, same caveat - a live check confirms
the remote command is still actually running - not a failure, call this tool again to
keep checking), `not_found` (no open connection has this handle; the response's `error`
explains: a handle is gone once its connection was closed or lost, after a reconnect to
that host, or once `ssh_cmd_clear_history` removed it)

A PID is not accepted here since 2.0.0 (up to 1.7 an unknown handle was also tried as a
background task's PID). Use `ssh_task_status(host=..., pid=..., wait_seconds=...)`.

---

### ssh_cmd_kill
Terminate a running command. No `host`: the server finds it from the `handle_id`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `handle_id` | int | Yes | - | Command handle ID |
| `signal` | int | No | 15 | Signal to send (15=TERM, 9=KILL) |
| `force` | bool | No | True | Force kill if process doesn't exit |
| `wait_seconds` | float | No | 1.0 | Seconds to wait before force kill |

**Returns:** Kill result dictionary, including `force_kill_used` (bool) - True iff
the SIGKILL fallback was actually attempted (the initial signal alone was not
enough), regardless of whether the fallback itself succeeded; False if the initial
signal alone was sufficient, the process was already gone, or `force=False`.

---

### ssh_cmd_output
Retrieve output from a command. No `host`: the server finds it from the `handle_id`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `handle_id` | int | Yes | - | Command handle ID |
| `lines` | int | No | None | How many lines: the most recent N (default 50), or N from `start_line` |
| `stream` | str | No | `'stdout'` | Which captured stream to retrieve - `'stdout'` or `'stderr'`. Not interleaved - call twice for both |
| `start_line` | int | No | None | Page from this line (1 = the command's first line). Use it to read what a truncated `ssh_cmd_run` response didn't include. A line dropped past the 2 MB limit gives an error naming the first available line |

**Returns:** List of output lines from the selected stream

---

### ssh_cmd_history
Get command execution history: of one connected host, or of all open connections
merged by start time when `host` is omitted. The history of a connection that was
closed or lost is gone with it.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `limit` | int | No | None | Max entries to return |
| `include_output` | bool | No | False | Include output snippets |
| `output_lines` | int | No | 3 | Lines per output snippet |
| `reverse` | bool | No | False | Reverse chronological order |
| `pattern` | str | No | None | Filter by command pattern |
| `include_internal` | bool | No | True | Include the commands other tools ran internally (e.g. the steps of a sudo file write, the OS probe at connect). `False` shows only commands run with `ssh_cmd_run`/`ssh_task_launch` |
| `host` | str | No | None | A connected host (alias or `user@host` key). Omit for all open connections |

**Returns:** List of command history entries, each with `host` (the connection the command ran on), `handle_id` (also as `id`; unique across all connections) and `origin` (`user`, an internal origin, or `operation` for a handed-off tool call)

---

### ssh_cmd_clear_history
Clear the command history of one connected host, or of all open connections when
`host` is omitted. Finished long-running operations are removed too; ones still
running stay, so they can still be polled.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | No | None | A connected host (alias or `user@host` key). Omit for all open connections |

**Returns:** `{'status': 'success', 'message', 'cleared_entries'}`

---

## Background Tasks (`ssh_task_*`)

### ssh_task_launch
Launch a command in the background.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `command` | str | Yes | - | Command to execute |
| `use_sudo` | bool | No | False | Run with sudo |
| `stdout_log` | str | No | Auto | Path for stdout log |
| `stderr_log` | str | No | Auto | Path for stderr log. Default: the same file as stdout on Linux/macOS, a sibling `<name>_err.log` on Windows |
| `log_output` | bool | No | True | Whether to log output |

**Returns:** Dictionary with `command`, `pid`, `start_time`, `stdout_log`, `stderr_log`. The log paths are where output really goes on the remote host, or `None` for a discarded stream

**Fails instead of returning a PID** (Linux/macOS) if a log file can't be created (missing or unwritable directory) or, with `use_sudo`, if sudo itself fails - nothing is launched in either case. With `use_sudo`, logs in a directory only root can write (e.g. a root-owned scratch dir) are created and written as root.

---

### ssh_task_status
Check status of a background task.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `pid` | int | Yes | - | Process ID to check |
| `wait_seconds` | float | No | 0 | Wait up to this long for the process to exit before answering; returns early when it is gone. Clamped to the server's wait cap (50 s). Since 1.7.1 |

**Returns:** Dictionary with `pid`, `status`, `running`, `timestamp` (and `waited_seconds` when `wait_seconds` was given)

To wait for a task, call it with `wait_seconds=30` until `running` is `false`.

A PID belongs to one host: pass the `host` the task was launched on. If the PID was
launched with `ssh_task_launch` on another open connection, the result has a `warning`
that names that host, because the answer is then about a different process.

---

### ssh_task_kill
Terminate a background task.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `pid` | int | Yes | - | Process ID to kill |
| `signal` | int | No | 15 | Signal to send |
| `use_sudo` | bool | No | False | Use sudo for kill |
| `force` | bool | No | True | Force kill if needed |
| `wait_seconds` | float | No | 1.0 | Wait before force kill |

**Returns:** Dictionary with `pid`, `result`, `signal`, `force_kill_used` (bool - True
iff the SIGKILL fallback was actually attempted, regardless of whether it succeeded;
see `ssh_cmd_kill` above for the full explanation)

A PID belongs to one host. If the PID was launched with `ssh_task_launch` on another
open connection, the call is refused and nothing is killed.

**Result values:** `killed`, `already_exited`, `failed_to_kill`, `error`

---

## File Operations (`ssh_file_*`)

### ssh_file_stat
Get file or directory metadata.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Path to file/directory |

There is no `use_sudo` here (the check goes over SFTP as the login user). For a path
only root can see, use `ssh_cmd_run` with `use_sudo=True` and `stat`/`ls -l`.

**Returns:** Dictionary with `exists`, `type`, size, permissions, ownership, timestamps.
`exists: false` only for a real "not found". If the check itself fails (permission denied,
or no usable SFTP on this host), `exists` is `null` with the reason in `error`.

---

### ssh_file_read
Read file contents directly via SFTP.

This tool reads raw bytes using SFTP and decodes them client-side, bypassing any shell or console encoding issues. **Recommended for reading files on Windows** where PowerShell's console encoding can corrupt Unicode characters.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | Path to file to read |
| `encoding` | str | No | "utf-8" | Character encoding to use |
| `max_size` | int | No | 10MB | Maximum file size (0 for no limit) |

**Returns:** Dictionary with `success`, `content`, `size`, `encoding`

**Why use this instead of `ssh_cmd_run` with `cat`/`Get-Content`?**
- Works correctly with Unicode on ALL platforms including Windows
- Bypasses Windows PowerShell's OEM code page encoding problem
- More efficient for binary-safe file transfer
- No shell escaping issues with special characters in content

---

### ssh_file_write
Create a new file or overwrite/append to an existing file with specified content.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | Path to write |
| `content` | str | Yes | - | Content to write |
| `append` | bool | No | False | Append instead of overwrite |
| `use_sudo` | bool | No | False | Use sudo |
| `mode` | int | No | None | File permissions to set after writing (octal, e.g. `0o644`) |
| `create_dirs` | bool | No | False | Create parent directories if they don't exist |

**Returns:** Dictionary with `success`, `file_path`, `bytes_written`, `mode`, `append`

---

### ssh_file_transfer
Transfer files between local and remote.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `direction` | str | Yes | - | "upload" or "download" |
| `local_path` | str | Yes | - | Local file path |
| `remote_path` | str | Yes | - | Remote file path |
| `use_sudo` | bool | No | False | Use sudo for remote operations |
| `create_dirs` | bool | No | False | Create the destination's parent folder if it is missing: the local folder for a download, the remote folder for an upload |
| `line_endings` | str | No | "keep" | `"keep"`: transfer the bytes unchanged. `"lf"`: convert to Unix line endings. `"crlf"`: convert to Windows line endings. Only text files are converted |

**Returns:** Transfer status dictionary. With `line_endings` set it also has
`line_endings` and `line_endings_converted` (how many line endings changed), or
`line_endings_note` for a binary file, which is transferred unchanged.

A missing file or folder is reported with the side it is on: the local machine (the
one running the server) or the named host. To copy a file from one host to another,
download it from the first and upload it to the second; see
[Working with Several Hosts](35-multiple-hosts.md).

A text file with Windows (CRLF) line endings uploaded to a Linux or macOS host with
`"keep"` arrives unchanged and the result carries a `warning`: a shell script or config
file with CRLF often fails there. Pass `line_endings="lf"` when uploading such a file from
a Windows machine. `ssh_dir_transfer` does not convert; on such an upload its result has
`crlf_text_files` (the count) and a `warning`.

---

### ssh_file_copy
Copy a file on the remote system.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `source_path` | str | Yes | - | Source file path |
| `destination_path` | str | Yes | - | Destination path |
| `append_timestamp` | bool | No | False | Insert a timestamp before the destination's extension (`/etc/hosts.bak` becomes `/etc/hosts.20260704T153045.bak`) - handy for backups before an edit |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** Dictionary with `success`, `source`, `destination`

---

### ssh_file_move
Move or rename a file or directory.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `source` | str | Yes | - | Source path |
| `destination` | str | Yes | - | Destination path |
| `overwrite` | bool | No | False | Overwrite destination if it exists |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** Dictionary with `success`, `source`, `destination`

---

### ssh_file_find_lines_with_pattern
Search for lines matching a pattern.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | File to search |
| `pattern` | str | Yes | - | Search pattern |
| `regex` | bool | No | False | Treat `pattern` as a regular expression (otherwise literal text) |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** Dictionary with `total_matches`, `matches` (list of line info)

---

### ssh_file_get_context_around_line
Get surrounding context for a line.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | File path |
| `match_line` | str | Yes | - | Line to find |
| `context` | int | No | 3 | Lines of context |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** Dictionary with `match_found`, `match_line_number`, `context_block`

---

### ssh_file_replace_line
Replace a unique line in a file with a new line. The match must be exact (whitespace-trimmed) and unique in the file.
Like the other line-edit tools, it keeps the file's own line endings (CRLF stays CRLF),
and a `use_sudo` edit keeps the file's owner and mode.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | File path |
| `match_line` | str | Yes | - | Exact line content to match and replace |
| `new_line` | str | Yes | - | Replacement line |
| `use_sudo` | bool | No | False | Use sudo |
| `force` | bool | No | False | No longer needed (kept for compatibility) - a sudo edit reads the file with sudo, and fails with "Nothing was changed" if it can't |

**Returns:** Dictionary with `success`, `lines_written` (or `error` on failure)

---

### ssh_file_replace_line_multi
Replace a unique line with one or more new lines (or delete it, with an empty list).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | File path |
| `match_line` | str | Yes | - | Exact line content to match and replace |
| `new_lines` | list[str] | Yes | - | Lines to insert in place of the match (`[]` deletes the line) |
| `use_sudo` | bool | No | False | Use sudo |
| `force` | bool | No | False | No longer needed (kept for compatibility) - a sudo edit reads the file with sudo, and fails with "Nothing was changed" if it can't |

**Returns:** Dictionary with `success`, `lines_written` (or `error` on failure)

---

### ssh_file_insert_lines_after_match
Insert lines after a matching line.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | File path |
| `match_line` | str | Yes | - | Line to match |
| `lines_to_insert` | list | Yes | - | Lines to insert |
| `use_sudo` | bool | No | False | Use sudo |
| `force` | bool | No | False | No longer needed (kept for compatibility) - a sudo edit reads the file with sudo, and fails with "Nothing was changed" if it can't |

**Returns:** Dictionary with `success`, `lines_inserted`

---

### ssh_file_delete_line_by_content
Delete a line matching a unique content string.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `file_path` | str | Yes | - | File path |
| `match_line` | str | Yes | - | Exact line content to match and delete |
| `use_sudo` | bool | No | False | Use sudo |
| `force` | bool | No | False | No longer needed (kept for compatibility) - a sudo edit reads the file with sudo, and fails with "Nothing was changed" if it can't |

**Returns:** Dictionary with `success` (or `error` on failure - no `lines_deleted` count is returned)

---

## Directory Operations (`ssh_dir_*`)

### ssh_dir_transfer
Transfer a directory between local and remote using archive-based transfer
(archives locally/remotely, transfers, extracts on the other side). Archive format
is chosen automatically by remote OS: `tar.gz` on Linux/macOS, `zip` on Windows.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `direction` | str | Yes | - | `"upload"` (local to remote) or `"download"` (remote to local) |
| `local_path` | str | Yes | - | Local directory path |
| `remote_path` | str | Yes | - | Remote directory path |
| `use_sudo` | bool | No | False | Use sudo for remote archive/extract operations (Linux/macOS only) |

**Where the files end up** (`files_location` in the result): upload places the *contents* of `local_path` directly in `remote_path`; download places the remote folder itself inside `local_path` (`local_path/<folder name>/...`).

**Returns:** Dictionary with `success`, `operation`, `local_path`, `remote_path`, `archive_format`, `files_location`, `files_transferred` (regular files only), `directories` (subfolders, not counting the top folder), `payload_bytes` (total size of the files), `archive_bytes` (compressed archive actually sent) and `bytes_transferred` (same as `archive_bytes`)

---

### ssh_dir_mkdir
Create a directory.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Directory path |
| `use_sudo` | bool | No | False | Use sudo |
| `mode` | int | No | 0o755 | Directory permissions |

**Returns:** Status dictionary

---

### ssh_dir_remove
Remove a directory.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Directory path |
| `use_sudo` | bool | No | False | Use sudo |
| `recursive` | bool | No | False | Remove recursively |

**Returns:** Status dictionary

---

### ssh_dir_list_files_basic
List directory contents.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Directory path |

**Returns:** List of filenames

---

### ssh_dir_list_advanced
List directory contents recursively with detailed information.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Directory path |
| `max_depth` | int | No | None | Maximum recursion depth (None for unlimited) |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** List of file/directory metadata dictionaries

---

### ssh_dir_search_glob
Recursively search for files matching a filename glob pattern.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Base directory to search from |
| `pattern` | str | Yes | - | Glob pattern (e.g., `*.txt`) |
| `max_depth` | int | No | None | Maximum recursion depth (None for unlimited) |
| `include_dirs` | bool | No | False | Include matching directories in results |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** List of matching file/directory info dictionaries

---

### ssh_dir_search_files_content
Search file contents (grep-like).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `dir_path` | str | Yes | - | Directory to search in |
| `pattern` | str | Yes | - | Text or pattern to search for |
| `regex` | bool | No | False | Treat `pattern` as a regular expression |
| `case_sensitive` | bool | No | True | Perform case-sensitive search |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** List of matches with file, line number, content (empty list = no matches, and every file was searched). If some files or folders could not be searched (unreadable; on Windows also files over 10 MB), it returns `{"status": "incomplete", "matches": [...], "skipped": [{"path", "reason"}], "skipped_count", "note"}` instead, so a missing result is never presented as "not found". On Windows the whole search runs over SFTP, so non-ASCII file names and content are handled correctly.

---

### ssh_dir_calc_size
Calculate directory size.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Directory path |

Sums the regular files the login user can read (no `use_sudo`).

**Returns:** Dictionary with size in bytes and human-readable format

---

### ssh_dir_delete
Delete a directory and contents.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Directory path |
| `use_sudo` | bool | No | False | Use sudo |
| `dry_run` | bool | No | True | Preview without deleting |

**Returns:** Status dictionary (set `dry_run=False` to actually delete)

---

### ssh_dir_batch_delete_files
Delete all files matching a pattern under a directory.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `path` | str | Yes | - | Base directory to search in |
| `pattern` | str | Yes | - | File pattern to match for deletion (e.g. `*.tmp`) |
| `dry_run` | bool | No | True | Preview deletion without actually deleting |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** Status with list of affected files

---

### ssh_dir_copy
Copy a directory recursively.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `source_path` | str | Yes | - | Source directory path |
| `destination_path` | str | Yes | - | Destination directory path |
| `overwrite` | bool | No | False | Overwrite existing files |
| `preserve_symlinks` | bool | No | True | Preserve symbolic links |
| `preserve_permissions` | bool | No | True | Preserve file permissions |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** Dictionary with copy operation details

---

## Archive Operations (`ssh_archive_*`)

### ssh_archive_create
Create a compressed archive from a directory.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `source_path` | str | Yes | - | Directory to archive |
| `archive_path` | str | Yes | - | Path for the created archive |
| `format` | str | No | "tar.gz" | Archive format |
| `use_sudo` | bool | No | False | Use sudo |

**Supported formats:** `tar.gz`, `tar` (Linux/macOS only). Windows always produces `.zip`
via `ssh_dir_transfer`/internal archive helpers, regardless of `format` - there is no
`format` choice on Windows and `zip` is not a valid value for this tool's `format` parameter.

**Returns:** `status`, `archive_created` (path), `format`, `size_bytes`. If the archive was
created but its size couldn't be read, it's still `success`, with `size_bytes: -1` and a
`size_error`. If `tar` itself fails, the error says a complete or partial archive may exist
at `archive_path` - check it before retrying.

---

### ssh_archive_extract
Extract a tar or tar.gz archive to a directory (or a `.zip` on Windows).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `host` | str | Yes | - | Connected host: alias or `user@host` key |
| `archive_path` | str | Yes | - | Path to the archive file |
| `destination_path` | str | Yes | - | Directory to extract to |
| `overwrite` | bool | No | False | Overwrite existing files |
| `use_sudo` | bool | No | False | Use sudo |

**Returns:** `status`, `destination_path`, `files_extracted` (number of files), `directories` (number of folders), `extracted_files` (the first 50 file paths, relative to the destination), `extracted_files_truncated`, and a `note` when there are more (list them with `ssh_dir_search_glob` on the destination) or when existing files were kept because `overwrite=False`

---

## Common Parameters

### host
Every tool that acts on a remote machine takes `host` as its first parameter: the
alias or `user@host` key of a host connected with `ssh_conn_connect`. There is no
default and no "current" host. See [The `host` Parameter](#the-host-parameter).

### use_sudo
Many tools support the `use_sudo` parameter for privileged operations:
- File operations in protected directories (`/etc`, `/root`, `/opt`)
- Process management for other users' processes
- Directory operations in system locations

Passwordless sudo is tried first. Otherwise the sudo password is taken from the host
configuration and sent to `sudo` over the SSH channel's input - never on the command
line. On Windows `use_sudo` is ignored; connect as an administrator instead.

Tools without `use_sudo`: `ssh_file_read`, `ssh_file_stat`, `ssh_dir_list_files_basic`
and `ssh_dir_calc_size`.

### Timeouts
- `io_timeout`: Maximum silence before the call returns (the command keeps running)
- `wait_timeout`: Maximum elapsed time before the call returns (the command keeps running)
- `runtime_timeout`: Maximum total execution time - the only one that kills the command
- `wait_seconds`: Time to wait before checking/killing

### dry_run
Destructive operations (`ssh_dir_delete`, `ssh_dir_batch_delete_files`) default to `dry_run=True`. Set to `False` to actually perform the operation.

---

## Status Codes

Common status values returned by tools:

| Status | Meaning |
|--------|---------|
| `success` | Operation completed successfully |
| `error` | General error occurred |
| `command_failed` | Command exited with non-zero code |
| `io_timeout` | No output within `io_timeout`; the command is still running |
| `wait_timeout` | `wait_timeout` (or the 50s wait cap) elapsed; the command is still running |
| `in_progress` | A tool other than `ssh_cmd_run` is still working; poll its `handle_id` |
| `cwd_not_found` | `ssh_cmd_run`'s `cwd` doesn't exist; nothing was run |
| `sudo_required` | sudo needs a password and none is configured |
| `runtime_timeout` | Total runtime exceeded limit |
| `busy` | Another command or operation is running on the same host |
| `killed` | Process was terminated |
| `already_exited` | Process already finished |

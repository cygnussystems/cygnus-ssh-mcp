# Command Execution Guide

## Overview

The SSH MCP Server provides robust command execution capabilities with timeout handling, output management, and process control. This guide covers the command execution tools and their usage patterns.

## Core Tools

### ssh_cmd_run (Primary Tool)

The main tool for executing commands on a remote host. Like every tool that acts on a
remote machine, it takes a required `host`: the alias or `user@host` key of a host
connected with `ssh_conn_connect` (see
[Working with Several Hosts](35-multiple-hosts.md)). The examples on this page use a
host with the alias `prod`.

**Features:**
- Executes commands with configurable timeouts
- Captures output with status metadata
- Supports sudo elevation
- Tracks execution in command history

**Example:**
```
ssh_cmd_run(
    host="prod",
    command="ls -la /var/log",
    io_timeout=30.0,
    runtime_timeout=60.0,
    use_sudo=False
)
```

**Three independent timeout knobs** (see [Timeout Management](#timeout-management)
below): `io_timeout` (silence-based), `wait_timeout` (elapsed-based, regardless of
activity), and `runtime_timeout` (the only one that kills). All three are checked
concurrently - whichever of `io_timeout`/`wait_timeout` fires first hands back
control without touching the remote command; `runtime_timeout` always wins outright
if it fires, and kills.

> **Client request timeouts - keep each call under a minute.** Many MCP clients
> (OpenCode and anything else built on the MCP TypeScript SDK's defaults) abort a tool
> call after **60 seconds** with `MCP error -32001: Request timed out`. If that happens,
> the agent never sees the `io_timeout`/`wait_timeout` handoff, so it loses the command's
> `handle_id` and `pid`. To prevent this, the server caps how long a single `ssh_cmd_run` call
> blocks: **50s by default**, set with `--max-wait <seconds>` or `MCP_SSH_MAX_WAIT`
> (`0` disables it). A larger `wait_timeout` (or none) is clamped to the cap, and the
> call returns a normal `status='wait_timeout'` handoff with `wait_capped: true` and
> `requested_wait_timeout`. The command keeps running; poll it with
> `ssh_cmd_check_status`. Other tools, including `ssh_cmd_history` and
> `ssh_cmd_check_status`, answer immediately while an `ssh_cmd_run` is waiting. For
> anything that may take more than about a minute (package installs, image pulls,
> large downloads), `ssh_task_launch` is usually the better tool.

### Each command is a fresh process

Every `ssh_cmd_run` call starts a new, non-interactive shell on the host, runs your
command in it, and ends. Nothing carries over to the next call:

- **No working directory.** A `cd` in one call has no effect on the next; each call
  starts in the login user's home directory.
- **No environment.** `export VAR=...` and shell variables are gone when the call ends.
- **No interactive input.** There is no terminal, so a program that prompts
  (`apt install` without `-y`, an editor, `ssh` asking about a host key) waits for
  input that never comes and ends in an `io_timeout`. Use the non-interactive flags.

To combine steps, put them in one command (`cd /srv/app && git pull && make`), or
use the `cwd` parameter:

```
ssh_cmd_run(host="prod", command="make test", cwd="/srv/app")
```

`cwd` applies to that call only and **fails closed**: if the directory doesn't exist,
the command is not run at all and the status is `cwd_not_found`. It is available on
Linux, macOS and other POSIX hosts. On Windows it isn't (the SSH server's default
shell can be `cmd.exe` or PowerShell, and there is no single safe way to wrap both),
so use absolute paths or `cd /d C:\dir && command` there.

### Supporting Tools

| Tool | Purpose |
|------|---------|
| `ssh_cmd_check_status` | Monitor running command status |
| `ssh_cmd_kill` | Terminate running commands |
| `ssh_cmd_output` | Retrieve command output |
| `ssh_cmd_history` | Access execution records |
| `ssh_cmd_clear_history` | Clear command history |

---

## Timeout Management

Three independent knobs, all checked concurrently on every poll iteration. Two are
"soft" (never kill the remote command, just hand back control); one is "hard" (the
only one that ever kills).

### I/O Timeout (`io_timeout`) - soft, silence-based
- An **inactivity** timeout, not a total command timeout - it only measures silence
  since the last output
- Triggers when no output is received within the timeout period. A command that
  keeps producing output, however slowly, never triggers this - see `wait_timeout`
  below if you want a cap that applies regardless of activity
- Does **NOT** kill the remote command. Monitoring is handed off to a background
  thread that keeps collecting output and watching for the real exit code, so the
  command genuinely keeps running and finishing normally is still fully observable
  later. The response has `status='io_timeout'`, `still_running=True`, and an
  `handle_id`/`pid` to check back with via `ssh_cmd_check_status`/`ssh_cmd_output` - or to
  end it early with `ssh_cmd_kill` if you decide you don't want to wait for it
- Default: 60 seconds
- Use for: Commands that should produce regular output

### Wait Timeout (`wait_timeout`) - soft, elapsed-based

- A **total elapsed wait** cap, regardless of output activity - unlike `io_timeout`,
  this fires even while the command is actively producing output
- Same non-killing handoff behavior as `io_timeout`: the command keeps running in
  the background, and `ssh_cmd_check_status`/`ssh_cmd_output`/`ssh_cmd_kill` all work
  on it exactly the same way afterward
- Default: `None` (disabled) - only `io_timeout`/`runtime_timeout` apply unless you
  set this explicitly. Either way, the server's per-call wait cap (default 50s, see
  above) still applies, and a larger value is clamped to it (`wait_capped: true`)
- Use for: Checking in periodically on a command that's chatty but long-running
  (e.g. a `docker pull` with a constantly-updating progress bar, which would never
  go quiet enough to trigger `io_timeout`) - lets you decide whether to keep waiting,
  do something else, or kill it, rather than being blocked until it actually finishes

### Runtime Timeout (`runtime_timeout`) - hard, the only one that kills
- Limits total execution time regardless of output activity
- Hard stop - firing this **DOES** kill the remote command, on Linux, macOS, and
  Windows, including a command run with `use_sudo` (its whole process group is
  killed). This
  still applies even to a command that's already been handed off to background
  monitoring after an `io_timeout`/`wait_timeout` - it's enforced there too, with an
  internal safety ceiling applied automatically if you never set one, so a
  background-monitored command can never run completely unbounded
- Default: None (no limit) - set this generously (much longer than the command
  should ever realistically take); it's a safety net, not a UX mechanism
- Use for: Preventing runaway processes

### Timeout Priority
1. All three are checked every poll iteration; whichever of `io_timeout`/
   `wait_timeout` triggers first ends the local wait and hands off to background
   monitoring - neither kills anything
2. `runtime_timeout` is the one to rely on for an actual cap, since it's the only
   one that kills the remote process - this holds true both before and after a
   handoff to background monitoring
3. A background thread continues monitoring wall-clock duration and output after a
   soft timeout fires, so `ssh_cmd_check_status`/`ssh_cmd_output` continue to reflect
   reality (including the real exit code, once the command actually finishes) rather
   than going stale the moment this tool call returns

---

## Execution Flow

```
                    ┌─────────────────┐
                    │  ssh_cmd_run()  │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │ Command starts  │
                    │ (Handle ID      │
                    │  assigned)      │
                    └────────┬────────┘
                             │
            ┌────────────────┼────────────────┐
            │                │                │
    ┌───────▼───────┐ ┌──────▼──────┐ ┌───────▼───────┐
    │   Success     │ │   Timeout   │ │    Error      │
    │ (exit code 0) │ │ (I/O, wait, │ │ (non-zero     │
    │               │ │  or runtime)│ │  exit code)   │
    └───────┬───────┘ └──────┬──────┘ └───────┬───────┘
            │                │                │
            └────────────────┼────────────────┘
                             │
                    ┌────────▼────────┐
                    │ Store in        │
                    │ command history │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │ Return result   │
                    │ dictionary      │
                    └─────────────────┘
```

---

## Status Codes

### `ssh_cmd_run` response `status` field

| Status | Description | Exit Code |
|--------|-------------|-----------|
| `success` | Command completed | 0 |
| `command_failed` | Command exited with error | Non-zero |
| `cwd_not_found` | The `cwd` parameter didn't exist on the remote host - the command was **not** executed | N/A |
| `io_timeout` | No output within `io_timeout` - remote command was **not** killed, genuinely still running (background monitoring keeps collecting it) | N/A |
| `wait_timeout` | `wait_timeout` elapsed regardless of activity - remote command was **not** killed, genuinely still running (same as `io_timeout`) | N/A |
| `runtime_timeout` | `runtime_timeout` exceeded - an attempt was made to kill the remote command | N/A |
| `sudo_required` | Sudo access needed but not available | N/A |
| `busy` | Another `ssh_cmd_run` is still waiting on the same host, or another tool's operation is still running there | N/A |
| `error` | Unexpected failure. A dropped connection is reported as `CONNECTION_LOST` with `error_type: "connection_lost"` | N/A |

### `ssh_cmd_check_status` response `status` field

| Status | Description |
|--------|-------------|
| `completed` | Confirmed finished, `exit_code` is populated - including for a command that survived an `io_timeout`/`wait_timeout`, since background monitoring keeps watching for the real exit code |
| `running` | Still being actively monitored, including a command that's past an `io_timeout`/`wait_timeout` but hasn't finished yet - background monitoring has definite knowledge it's still going, not just a guess |
| `killed` | The remote process was confirmed terminated (e.g. `runtime_timeout` killed it, or a prior `ssh_cmd_kill` call found it already gone) - `exit_code` is not known, but treat this as terminal, same as `completed` |
| `completed_exit_code_unknown` | Rare fallback: monitoring stopped without a confirmed exit code (e.g. an unexpected error/lost connection during background monitoring) and a live check now confirms the remote process is no longer running - terminal, but the real exit code was never observed and cannot be recovered |
| `unknown_still_running` | Rare fallback (same caveat as `completed_exit_code_unknown`) - a live check confirms the remote command is still actually running - not a failure, call this tool again to keep checking |
| `not_found` | No open connection has this `handle_id`. A handle is gone once its connection was closed or lost, after a reconnect to that host, or once `ssh_cmd_clear_history` removed it; the response's `error` says so. A PID is not accepted here: use `ssh_task_status(host=..., pid=...)` |

### `ssh_cmd_kill` response `result` field

Note this is a separate field (`result`, not `status`) on the `ssh_cmd_kill` response.

| Result | Description |
|--------|-------------|
| `killed` | Process confirmed exited after the signal (or force-kill fallback) |
| `not_running` | Command was already not running when kill was attempted |
| `already_exited` | Process had already exited before the signal was sent |
| `failed_to_kill` | Process still running after signal (and force-kill, if attempted) |
| `invalid_pid` | The tracked PID was not a real value |
| `error` | Unexpected failure while attempting the kill |

---

## Output Management

### What's kept, and what's returned
- stdout and stderr are captured into **separate** buffers - never interleaved - and
  returned as two fields, `output` and `stderr` (up to 1.7.0 a `command_failed`
  response named stdout `stdout`; it now has `output`, and `stdout` as an alias). A command that succeeds can still have written to stderr
  (warnings, progress meters), so check `stderr` even on `status='success'`.
- **Kept in memory:** up to **2 MB per stream per command** (`--max-output` /
  `MCP_SSH_MAX_OUTPUT`). Past that, the **earliest** lines are dropped - and counted.
- **Returned inline:** `ssh_cmd_run` returns up to the **last 32 KB** of each stream
  (`--inline-output` / `MCP_SSH_INLINE_OUTPUT`), so a chatty command can't flood the
  caller's context.
- **Never silent:** every response has `output_truncated` / `stderr_truncated`. When
  true, it also has `output_lines_total`, `output_lines_returned`,
  `output_lines_dropped` (same with `stderr_` for stderr) and an `output_note` saying
  exactly which lines can still be paged and which were dropped for good.
- **Total memory:** at most **50 MB** across the command history
  (`--output-memory` / `MCP_SSH_OUTPUT_MEMORY`); when a new command starts over that,
  the oldest *finished* commands' output is released first.
- For very large output (logs, dumps), redirect to a file and read it with
  `ssh_file_read`, or use `ssh_task_launch`.

### Retrieving Output
`ssh_cmd_output`, `ssh_cmd_check_status` and `ssh_cmd_kill` take no `host`: a handle ID
is unique across all connections, so the server finds the host from it.
```
# Last N lines of stdout (default: last 50)
ssh_cmd_output(handle_id=1001, lines=50)

# Page from a given line (1 = the command's first line) - for truncated responses
ssh_cmd_output(handle_id=1001, start_line=1, lines=200)

# stderr instead
ssh_cmd_output(handle_id=1001, stream="stderr", start_line=1, lines=50)
```
Asking for a line that was dropped (past the 2 MB limit) returns an error naming the
first line still available.

### Output in History
```
ssh_cmd_history(
    host="prod",    # omit for all open connections
    include_output=True,
    output_lines=5  # Lines per entry
)
```
Note: with `include_output=True` each entry has an `output` (stdout) and a separate
`stderr` snippet.

---

## Long-Running Commands

For commands that may run for extended periods:

### Strategy 1: Increase Timeouts
```
ssh_cmd_run(
    host="prod",
    command="apt-get update",
    io_timeout=120.0,      # 2 minutes between outputs
    runtime_timeout=600.0,  # 10 minutes total
    use_sudo=True
)
```

### Strategy 2: Background Task
For very long operations, use background tasks instead:
```
ssh_task_launch(
    host="prod",
    command="long-running-script.sh",
    use_sudo=True
)
# Returns immediately with PID
# Check status later with ssh_task_status(host="prod", pid=...)
```

### Strategy 3: Check and Wait
```
# Start command
result = ssh_cmd_run(host="prod", command="make", io_timeout=5.0)

if result['status'] == 'io_timeout':
    handle_id = result['handle_id']  # also returned as 'id' (same value)

    # Check periodically
    while True:
        status = ssh_cmd_check_status(
            handle_id=handle_id,
            wait_seconds=5.0  # Wait then check
        )
        if status['status'] == 'completed':
            break
```

Note: `runtime_timeout` firing already kills the remote command (Linux, macOS and
Windows, with or without sudo), so there's nothing left to poll for in that case. Polling to wait
out a long command is the `io_timeout` pattern, shown above.

### Strategy 4: Periodic Check-Ins on a Chatty Command

`io_timeout` only fires on silence - a command that keeps producing output (a
verbose `docker pull`, a build with a constant progress bar) never triggers it, so
`ssh_cmd_run` would otherwise block for the command's entire duration. Use
`wait_timeout` to get control back periodically regardless of activity:

```
result = ssh_cmd_run(
    host="prod",
    command="docker pull large/image:latest",
    io_timeout=120.0,     # still catch genuine hangs/silence
    wait_timeout=20.0,    # but also check in every 20s even while it's chatty
    runtime_timeout=1800.0  # hard safety cap
)

if result['status'] in ('io_timeout', 'wait_timeout'):
    handle_id = result['handle_id']
    # Decide here: keep polling, do something else, or ssh_cmd_kill(handle_id) to
    # end it early - the command is still running either way.
```

---

## Process Termination

### Graceful Kill (SIGTERM)
```
ssh_cmd_kill(
    handle_id=1001,
    signal=15,      # SIGTERM
    force=True,     # Use SIGKILL if needed
    wait_seconds=2.0
)
```

### Immediate Kill (SIGKILL)
```
ssh_cmd_kill(
    handle_id=1001,
    signal=9,       # SIGKILL
    force=False     # Already using force signal
)
```

---

## Long-Running Tools (archives, transfers, searches, ...)

Every tool that works on a remote host follows the same rules as `ssh_cmd_run`:

- **It never blocks the server.** Status tools (`ssh_cmd_check_status`, `ssh_cmd_history`,
  `ssh_task_status`, `ssh_conn_is_connected`, `ssh_host_list`) always answer immediately.
- **It returns within the wait cap (50s).** If it isn't finished by then, the response is
  `{"status": "in_progress", "handle_id": ..., "tool": ..., "next_step": ...}`. The work
  keeps running; `ssh_cmd_check_status(handle_id=...)` returns `running`, then
  `completed` with `result` (the tool's normal response) or `failed` with `error`.
  Handed-off operations also appear in `ssh_cmd_history` with `origin: "operation"`.
- **One operation at a time per host.** Starting another tool (or `ssh_cmd_run`) on a host
  while one is still running there fails immediately with a `busy` error that names the
  host and the running handle - poll it instead of starting it again. Commands already
  handed off by `ssh_cmd_run` don't count. Other hosts are not affected: a long transfer
  on one host does not block a command on another (up to 1.7 the limit was one operation
  for the whole server).

While an operation runs, `ssh_cmd_check_status` also returns `elapsed_seconds` and
`progress`: the current `stage` (e.g. `archiving locally` → `uploading archive` →
`extracting on host` for a directory upload), `bytes_done` / `bytes_total` / `percent` for
file and directory transfers, counts such as `files_searched` (Windows content search), and
`last_update` / `seconds_since_update`. A long transfer over a slow link keeps advancing
`bytes_done`; if `last_update` stops moving for a long time, the operation may be stuck.

Fast calls are unchanged: they return their normal result directly.

## Concurrency

### Within One Connection
- Only one `ssh_cmd_run` (or other operation) can be *waiting* at a time per
  connection; a second one on the same host returns `busy` immediately
- A command that was handed off (`io_timeout` / `wait_timeout`) keeps running in the
  background and does **not** block new commands - several can run at once
- Status tools (`ssh_cmd_history`, `ssh_cmd_check_status`, `ssh_cmd_output`,
  `ssh_conn_is_connected`) answer immediately while a command runs

### Across Connections
Since 2.0.0 the server keeps several connections open at the same time (at most 8),
and each has its own lock. Work on different hosts runs side by side: while one host
is busy with a transfer or a waiting command, calls to the other hosts run normally.
A lost connection affects only its host. See
[Working with Several Hosts](35-multiple-hosts.md).

### Parallel Execution Options
To run several things at once on the **same** host:

1. **Background tasks** - `ssh_task_launch` returns at once; any number can run
2. **Handed-off commands** - a command past its `io_timeout`/`wait_timeout` keeps
   running while you start the next one
3. **Pipeline commands** - a single command with pipes or `&`

### Pipeline Example
```
# Execute as single command
ssh_cmd_run(
    host="prod",
    command="find /var/log -name '*.log' | xargs grep ERROR | head -20"
)
```

---

## Sudo Operations

### Basic Sudo Usage
```
ssh_cmd_run(
    host="prod",
    command="cat /etc/shadow",
    use_sudo=True
)
```

### How Sudo Works
1. Passwordless sudo is tried first (`sudo -n`); if it works, no password is used
2. Otherwise the server takes the sudo password from the host configuration
3. The command is wrapped as `sudo -k -S -p '' bash -c '<command>'` (`sh -c` on a host
   without bash)
4. The password is written to the command's input over the SSH channel. It is never
   part of the command line, so it doesn't appear in the host's process list (`ps`)
   or in the server's log
5. The input is then closed, so your command itself sees an empty stdin
6. Output is captured normally

If no password is configured and passwordless sudo doesn't work, the status is
`sudo_required`. On Windows there is no sudo: `use_sudo` is ignored, so connect as an
administrator.

### Verify Sudo Access
```
# Check before running privileged commands
ssh_conn_verify_sudo(host="prod")
# Returns: {"available": true, "passwordless": false, "requires_password": true}
```

---

## Command History

### View Recent Commands
```
ssh_cmd_history(
    limit=10,
    reverse=True  # Most recent first
)
# all open connections, merged by start time; add host="prod" for one host
```

### Search History
```
ssh_cmd_history(
    host="prod",
    pattern="apt",  # Filter by command text
    include_output=True
)
```

### History Entry Structure
```json
{
    "host": "prod",
    "id": 1001,
    "handle_id": 1001,
    "command": "ls -la",
    "exit_code": 0,
    "start_time": "2024-01-15T10:30:00Z",
    "end_time": "2024-01-15T10:30:01Z",
    "pid": 4821,
    "origin": "user",
    "output": ["file1.txt", "file2.txt", "..."]
}
```

Note: there is no `status` field here - `exit_code` is `null` if the command hasn't
completed (e.g. it's still running or hit an `io_timeout`). `output` is only present
when `ssh_cmd_history(include_output=True)` is used. `origin` is `user` for commands
run with `ssh_cmd_run`/`ssh_task_launch`; commands that other tools ran internally
have their own origin and can be left out with `include_internal=False`. `host` is the
connection the command ran on. Handle IDs count up from 1 across all connections of a
running server, so an ID names one command whatever its host (the examples here use
1001).

---

## Best Practices

1. **Set appropriate timeouts** based on expected command duration
2. **Use runtime_timeout** for commands with unpredictable output timing - it's the
   only knob that actually kills the remote command, so it's your real safety net
3. **Use wait_timeout** instead of (or alongside) `io_timeout` for commands that are
   chatty but long-running, so you still get periodic control back even though the
   command never goes quiet
4. **Check status codes** before assuming success
5. **Use background tasks** (`ssh_task_launch`) for operations that should survive
   you disconnecting/reconnecting, not just this call returning
6. **Verify sudo access** before running privileged commands
7. **Keep secrets off command lines** - commands and their output stay in the
   session's history, where the agent can read them. `ssh_cmd_clear_history` removes them
8. **Look at `ran_on`** in a result when several hosts are connected: it names the
   host the call ran on

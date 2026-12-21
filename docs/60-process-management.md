# Process Management

## Key Identifiers

The SSH MCP Server uses two types of identifiers for tracking processes:

### Handle ID
- **Purpose**: Tool-level command tracking
- **Scope**: Unique across all connections of the running server (one counter, starting at 1; a handed-off tool operation gets an ID above 1,000,000)
- **Lifetime**: Valid until its connection is closed or lost
- **Used by**: `ssh_cmd_*` tools (and any tool that answered `in_progress`)

**Characteristics:**
- Unique per command execution
- Counted across all connections, so `ssh_cmd_check_status`, `ssh_cmd_output` and `ssh_cmd_kill` need no `host`
- Kept in its connection's command history
- Invalidated when that connection is closed or lost

**Use cases:**
- Retrieving command output
- Checking execution status
- Accessing historical commands

### Process ID (PID)
- **Purpose**: OS-level process identification
- **Scope**: System-wide on one remote host (the same number can exist on two hosts)
- **Lifetime**: Exists while process runs
- **Used by**: `ssh_task_*` tools, always together with `host`

**Characteristics:**
- Assigned by remote OS kernel
- Ephemeral (exists only while process runs)
- Unique system-wide at any moment
- Recycled by OS after process ends

**Use cases:**
- Background task management
- Process monitoring and signals
- System-level debugging

---

## Identifier Relationships

```
┌─────────────────────────────────────────────────────────────┐
│        SSH Connection (one per connected host)               │
│                                                              │
│   ┌────────────────────────────────────────────────────┐    │
│   │              Command History Store                  │    │
│   │  ┌─────────┐  ┌─────────┐  ┌─────────┐            │    │
│   │  │ HID:1001│  │ HID:1002│  │ HID:1003│    ...     │    │
│   │  │ PID:5001│  │ PID:5002│  │ PID:5003│            │    │
│   │  └─────────┘  └─────────┘  └─────────┘            │    │
│   └────────────────────────────────────────────────────┘    │
│                                                              │
│   ┌────────────────────────────────────────────────────┐    │
│   │              Execution Lock (Busy Lock)             │    │
│   │   Only one call waits in the foreground at a time  │    │
│   └────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
                              │
                              │ SSH Channel
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                        Remote Host                           │
│                                                              │
│   Process Table:                                            │
│   PID 5001 → /bin/bash (exited)                            │
│   PID 5002 → find /var -name *.log (running)               │
│   PID 5003 → sleep 300 (running)                           │
└─────────────────────────────────────────────────────────────┘
```

---

The server holds one such connection for each connected host, each with its own
history store and its own lock. The examples below use a host connected under the
alias `myserver`.

## Execution Scenarios

### Sequential Execution
```bash
# Local terminal equivalent
$ command1 ; command2 ; command3
```

```
# SSH tool equivalent
ssh_cmd_run(host="myserver", command="command1")  # Handle-ID: 1001, PID: 5001
ssh_cmd_run(host="myserver", command="command2")  # Handle-ID: 1002, PID: 5002
ssh_cmd_run(host="myserver", command="command3")  # Handle-ID: 1003, PID: 5003
```

- New Handle-ID **and** PID for each command
- Each call is a fresh shell: no working directory or environment carries over
  (see [Command Execution](50-command-execution.md#each-command-is-a-fresh-process))
- A second call to the same host while the first is still waiting returns `busy`; a
  command that was handed off (`io_timeout`/`wait_timeout`) keeps running and doesn't
  block the next. Calls to other hosts are never blocked

### Pipeline Execution
```bash
# Local terminal equivalent
$ command1 | command2 | command3
```

```
# SSH tool equivalent (single command)
ssh_cmd_run(host="myserver", command="command1 | command2 | command3")  # Handle-ID: 1004, PID: 5004
```

- Single Handle-ID/PID for entire pipeline
- All commands share same execution context
- stdout and stderr are captured separately (`output` and `stderr`)

### Background Execution
```bash
# Local terminal equivalent
$ long_command &
```

```
# SSH tool equivalent
ssh_task_launch(host="myserver", command="long_command")  # PID: 5005
# Returns immediately, no Handle-ID
```

- Only PID returned (no Handle-ID)
- Does not block connection
- Output goes to log files

---

## Background Tasks

### Launching Tasks
```
result = ssh_task_launch(
    host="myserver",
    command="./process_data.sh",
    use_sudo=False,
    log_output=True
)
# Returns: {"pid": 12345, "stdout_log": "/tmp/task-12345.log", ...}
```

### Checking Task Status
```
status = ssh_task_status(host="myserver", pid=12345)
# Returns: {"pid": 12345, "status": "running", "running": true, ...}
```

### Terminating Tasks
```
result = ssh_task_kill(
    host="myserver",
    pid=12345,
    signal=15,        # SIGTERM first
    force=True,       # Then SIGKILL if needed
    wait_seconds=2.0
)
# Returns: {"pid": 12345, "result": "killed", ...}
```

### Task vs Command Comparison

| Aspect | ssh_cmd_run | ssh_task_launch |
|--------|-------------|-----------------|
| Blocking | Up to the wait cap (50s), then hands off | No |
| Output capture | Memory buffer (2 MB per stream) | Log files on the host |
| Identifier | Handle-ID (and PID) | PID only |
| History tracking | Yes | Yes (the launch) |
| Timeout support | Yes | No |
| Survives a disconnect | The process may, but its handle and output are lost | Yes |
| Long-running | Limited | Ideal |

The default log is `/tmp/task-<pid>.log` on Linux/macOS (stderr in the same file) and
`C:\Windows\Temp\task-<pid>.log` on Windows (stderr in `task-<pid>_err.log`). Read
it with `ssh_file_read` or `tail` via `ssh_cmd_run`.

---

## Orphaned Processes

**Scenario:** Network disconnect during command execution

**What happens:**
- The failing call returns a `CONNECTION_LOST` error naming the host
- Connections to other hosts stay open and keep working
- Handle-ID invalidated (connection-specific)
- The process may keep running on the remote OS, or be ended by the SSH server when
  the session closes - check before assuming either
- Output buffer lost

**Recovery:**

1. **Reconnect** to the host:
   ```
   ssh_conn_connect(host="myserver")
   ```

2. **Check whether the process is still there:**
   ```
   ssh_cmd_run(host="myserver", command="ps aux | grep process_name")
   ```

3. **If it is still running and you want it gone, kill it by PID:**
   ```
   ssh_task_kill(host="myserver", pid=5001)
   ```

The command history belongs to the connection, so it starts empty after a reconnect.
For work that must survive a dropped connection, use `ssh_task_launch` from the start.

---

## Frequently Asked Questions

**Q: Can multiple Handle-IDs reference the same PID?**

A: Only in rare cases:
- Process survives connection drop/reconnect
- Manual PID reuse by OS (unlikely during same session)

**Q: How are PIDs assigned?**

A: By the remote OS kernel, completely independent of Handle-IDs. The MCP server has no control over PID assignment.

**Q: What's the maximum Handle-ID value?**

A: There isn't one that matters - sequential integers from one counter for all connections. The counter starts at 1 when the server starts and does not restart on a reconnect, so an ID is never reused while the server runs.

**Q: How to track processes across connections?**

A: Use PID with `ssh_task_status(host=..., pid=...)`. PIDs persist on the remote system regardless of your connection state.

**Q: Which host does a handle belong to?**

A: The one its command ran on. The handle tools find it themselves, the result of `ssh_cmd_check_status` names it in `ran_on`, and each `ssh_cmd_history` entry has a `host` field.

**Q: What happens to background tasks if I disconnect?**

A: They continue running. They are launched with `nohup` on Linux/macOS and through WMI on Windows, so they don't depend on the SSH session.

---

## Process Signals

Common signals for process control:

| Signal | Number | Description |
|--------|--------|-------------|
| SIGTERM | 15 | Graceful termination request |
| SIGKILL | 9 | Immediate termination (cannot be caught) |
| SIGINT | 2 | Interrupt (like Ctrl+C) |
| SIGHUP | 1 | Hangup (terminal closed) |

### Signal Usage
```
# Graceful stop
ssh_task_kill(host="myserver", pid=12345, signal=15)

# Force stop
ssh_task_kill(host="myserver", pid=12345, signal=9)

# Graceful with force fallback
ssh_task_kill(host="myserver", pid=12345, signal=15, force=True, wait_seconds=5.0)
```

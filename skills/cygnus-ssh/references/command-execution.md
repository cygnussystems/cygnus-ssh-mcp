# Command execution in depth

How `ssh_cmd_*` and `ssh_task_*` actually behave. Read this when a command is
long-running, timed out, needs to be stopped, or produced more output than fits.

## Contents

- The mental model
- `ssh_cmd_run` timeouts
- Polling after a handoff
- Reading large output
- Stopping things
- `ssh_task_launch`
- Concurrency
- Recipes

## The mental model

One SSH connection stays open between calls (authentication, the cached sudo
password, and command history persist). But every `ssh_cmd_run` opens a **new
channel and a new remote process**. Nothing a previous call did to the shell
survives:

```text
ssh_cmd_run(host, "cd /var/log")        # runs, exits
ssh_cmd_run(host, "ls")                 # lists the LOGIN directory, not /var/log
ssh_cmd_run(host, "cd /var/log && ls")  # correct
ssh_cmd_run(host, "ls", cwd="/var/log") # correct (Linux/macOS)
```

Same for `export FOO=1`, `source venv/bin/activate`, aliases. Put setup and the
command in one call: `cd /srv/app && . .venv/bin/activate && python manage.py check`.

`cwd=` fails closed: if the directory doesn't exist, the command is not run at
all and status is `cwd_not_found`. It also applies under `use_sudo=True`. Not
available on Windows (raises an error) - use `cd /d C:\path && ...` there.

## `ssh_cmd_run` timeouts

| Knob | Fires when | Kills the remote command? |
|---|---|---|
| `io_timeout` (default 60) | No output for N seconds | **No** - hands off, keeps running |
| `wait_timeout` (default none) | N seconds have passed, even if output is flowing | **No** - hands off, keeps running |
| `runtime_timeout` (default none) | Total runtime exceeds N seconds | **Yes** - tries to kill it |
| server wait cap (default 50 s) | Every call, always | No - same handoff as `wait_timeout`, with `wait_capped: true` |

The wait cap exists because most MCP clients abort a tool call at ~60 s; a
call that ran longer would lose the handle. So a single `ssh_cmd_run` call
returns within ~50 s no matter what you ask for. `io_timeout=600` does not mean
"wait 10 minutes" - it means "tolerate up to 10 minutes of silence" across the
whole lifetime of the background monitoring.

`runtime_timeout` is a safety net for runaway commands. Set it well above the
expected duration (installs: 30-60 min). Never use it to make a call return
sooner - use `wait_timeout` for that.

## Polling after a handoff

When status is `io_timeout` or `wait_timeout`, the response has
`still_running: true` and an `id`. A background monitor keeps collecting the
output and the real exit code.

```text
r = ssh_cmd_run(host, "apt-get update", use_sudo=True, wait_timeout=30)
# r.status == "wait_timeout", r.id == 17
loop:
  s = ssh_cmd_check_status(handle_id=17, wait_seconds=15)
  if s.status in ("completed", "killed", "completed_exit_code_unknown"): break
  # optionally: ssh_cmd_output(handle_id=17, lines=20) to show progress
```

Status values from `ssh_cmd_check_status`:

| Status | Meaning | Action |
|---|---|---|
| `running` | Still going, monitored live | Keep polling |
| `unknown_still_running` | Monitor lost track; live check says it is alive | Keep polling |
| `completed` | Finished; `exit_code` is real | Done - check exit code and output |
| `killed` | Confirmed terminated (runtime_timeout or kill) | Done - no exit code |
| `completed_exit_code_unknown` | Gone, exit code never captured | Done - read output to judge |
| `not_found` | No open connection has this handle - usually its host was reconnected or disconnected | Handles don't survive that; check the effect directly |

If `handle_id` isn't a command handle, `ssh_cmd_check_status` falls back to
treating it as a task PID and returns a different vocabulary
(`running`/`exited`/`invalid`). Use `ssh_task_status` for PIDs to avoid that.

`wait_seconds` is also clamped to the wait cap; short waits (5-30 s) in a loop
work best.

## Reading large output

- Each stream (`output` = stdout, `stderr`) is returned inline up to ~32 KB
  (the most recent part). `output_truncated` / `stderr_truncated` say whether
  anything was left out, and `output_note` says how to get it.
- `ssh_cmd_output(handle_id, lines=N, stream="stdout"|"stderr", start_line=K)`
  pages through what the server kept (~2 MB per stream per command).
- For more than that, redirect on the remote side
  (`cmd > /tmp/out.txt 2>&1`) and read the file with `ssh_file_read`, or
  `grep`/`tail` it with `ssh_cmd_run`.
- Prefer narrowing at the source: `journalctl -u nginx -n 200 --no-pager`,
  `| tail -50`, `| grep -i error`. Always pass `--no-pager` / `-n` to tools
  that page (journalctl, git log, systemctl), since there is no TTY.

## Stopping things

- `ssh_cmd_kill(handle_id, signal=15, force=True, wait_seconds=...)` - kill a
  command started by `ssh_cmd_run`, including one that was handed off. Sends
  the signal, then SIGKILL if it doesn't exit (`force`).
- `ssh_task_kill(host, pid, signal=15, use_sudo=..., force=True)` - kill any real
  remote PID (from `ssh_task_launch`, or the `pid` field of `ssh_cmd_run`).
  Use `use_sudo=True` for processes started with sudo; on Linux/macOS it kills
  the whole process group so sudo's child doesn't survive.
- Windows: kills use `taskkill /F /T`, which takes down the whole process tree.

## `ssh_task_launch`

Fire and forget. Returns `{pid, start_time, stdout_log, stderr_log}` right away.
The task is fully detached - it survives the call, a disconnect, and a
reconnect.

- Default logs: `/tmp/task-<pid>.log` (stdout+stderr together) on Linux/macOS;
  `C:\Windows\Temp\task-<pid>.log` and `task-<pid>_err.log` on Windows.
- `ssh_task_status(host, pid)` is a live check every call: `running`, `exited`,
  `invalid`. It does **not** report the exit code. If you need it, make the
  command record it: `sh -c 'make -j4; echo "EXIT:$?"'` and look for `EXIT:` in
  the log.
- Read progress with `ssh_file_read(host, stdout_log)`; for a quick tail use
  `ssh_cmd_run(host, "tail -n 30 /tmp/task-1234.log")`.
- On Linux/macOS a returned PID always means the task really started - if the
  log can't be created or sudo fails, the launch errors instead.

## Concurrency

- One tool call per host waits in the foreground at a time. A second one on the
  same host returns `busy` and names what is running. Poll or wait for that
  first, or work on another host meanwhile.
- Commands that were handed off (`io_timeout`/`wait_timeout`) keep running in
  the background and do **not** block new `ssh_cmd_run` calls, so several
  remote commands can run at once that way.
- For real parallel work, use several `ssh_task_launch` tasks.

## Recipes

**Install packages (Debian/Ubuntu):**
```text
ssh_task_launch(host, "DEBIAN_FRONTEND=noninteractive apt-get install -y nginx; echo EXIT:$?", use_sudo=True)
-> poll ssh_task_status(host, pid) every ~20 s; read the log; confirm EXIT:0
```

**Watch a service restart:**
```text
ssh_cmd_run(host, "systemctl restart nginx && systemctl is-active nginx", use_sudo=True)
ssh_cmd_run(host, "journalctl -u nginx -n 50 --no-pager", use_sudo=True)
```

**Avoid interactive prompts** - there is no TTY and no way to answer a prompt.
Use `-y`, `DEBIAN_FRONTEND=noninteractive`, `--batch`, `--no-pager`,
`GIT_TERMINAL_PROMPT=0`, `ssh -o BatchMode=yes`. A command waiting for input
looks like an `io_timeout` that never finishes; kill it and rerun it
non-interactively.

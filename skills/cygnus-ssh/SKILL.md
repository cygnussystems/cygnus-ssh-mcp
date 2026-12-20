---
name: cygnus-ssh
description: How to manage remote servers well through the cygnus-ssh-mcp server (tools named ssh_conn_*, ssh_cmd_*, ssh_task_*, ssh_file_*, ssh_dir_*, ssh_archive_*, ssh_host_*). Use when the user asks to connect to, inspect, administer, troubleshoot, edit config files on, deploy to, or transfer files to/from a Linux, macOS, Windows, BSD, router or NAS host over SSH, or mentions a host alias they have configured. Covers choosing between ssh_cmd_run and ssh_task_launch, timeout and polling semantics, safe file editing, sudo, credential safety, and platform quirks (Windows cmd.exe, BusyBox, no-SFTP hosts).
license: GPL-3.0
---

# Using cygnus-ssh-mcp

cygnus-ssh-mcp gives you ~46 purpose-built SSH tools instead of one generic
command runner. They are only as good as the tool you pick for each step. This
skill is the working knowledge that the individual tool descriptions don't
spell out: which tool to reach for, how the timeouts really behave, and what
differs between platforms.

This skill needs the cygnus-ssh-mcp server (a Python package of that name on
PyPI). If its tools are not available, the server isn't installed or isn't
connected: tell the user, so they can install it and add it to their MCP client
config. Don't install it yourself, and don't fall back to running `ssh` from a
local shell unless the user asks for that.

## Golden rules

1. **Never read the host config file** (`~/.mcp_ssh_hosts.toml` or
   `./mcp_ssh_hosts.toml`) - not with a file tool, not with a shell, not with
   `ssh_file_read`. It holds every host's passwords in plaintext. Use
   `ssh_host_list`, `ssh_conn_add_host`, `ssh_host_update`, `ssh_host_remove`,
   `ssh_host_use_config`; none of them ever return stored credentials.
2. **One active connection at a time.** `ssh_conn_connect` switches the whole
   session to that host; every other tool acts on it. Before acting on a
   different host, connect to it - and say which host you are on when it
   matters.
3. **Each `ssh_cmd_run` is a fresh process.** `cd`, `export`, and shell
   variables do not carry over to the next call. Use absolute paths, chain with
   `&&`, or pass `cwd=` (Linux/macOS only; fails closed if the directory is
   missing - the command never runs).
4. **A timeout is not a failure.** `io_timeout` / `wait_timeout` mean "stopped
   waiting", not "stopped running". Poll the handle; **never rerun** the
   command - you would run it twice.
5. **Prefer the purpose-built tool over shell one-liners.** Read files with
   `ssh_file_read`, edit with the line tools, search with `ssh_dir_search_*`.
   They are encoding-safe, quoting-safe, and give structured results.
6. **Destructive directory tools default to dry run.** `ssh_dir_delete` and
   `ssh_dir_batch_delete_files` only preview unless you pass `dry_run=False`.
   Show the user the preview before deleting anything that matters.
   `ssh_dir_remove` has no preview - it acts immediately. The same care applies
   when you delete through the shell: for "older than N days" and other cases
   the delete tools can't express, **list first** (`find ... -print`), show the
   user the list, then **stop and wait for their answer**. Listing and deleting
   in the same turn is not a preview. Run the same `find` with `-delete` only
   after they agree (unless they already told you to delete without asking).

## Starting a session

1. `ssh_host_list` - see configured hosts (alias, description, `config_path`).
2. `ssh_conn_connect(host_name=<alias or user@host>)` - the response tells you
   `os_type` (`linux`, `macos`, `windows`, or `flex` for BSD/other POSIX), the
   OS version, and for linux/flex the `capabilities` and
   `capability_warnings`. **Read the warnings** - they tell you up front if the
   host lacks SFTP, bash, sudo, or GNU tools, and which tools will refuse.
3. If you will need root: `ssh_conn_verify_sudo` before the first
   `use_sudo=True`.

**Host keys.** The server checks each host's SSH key (1.7.0+). The first connect
to a host records its key; if a later connect is refused because the key
changed or doesn't match a pin, **stop and tell the user** - quote the
fingerprints from the error. It may be a reinstalled host, or someone
intercepting the connection. Only the user can decide which; never set
`host_key_policy` to `off`, or change a pin, just to get connected. The two
refusals have different fixes once the user has confirmed the new key: a
**changed key** is fixed by removing the host's old line from the known-hosts
file; a **pin mismatch** only by updating or clearing the pin
(`ssh_host_update`) - a pin overrides the known-hosts files.

**Approvals.** The tools are annotated (read-only vs. destructive), so the
user's client may ask them to confirm commands, deletions and overwrites. A
declined call is the user's decision: don't retry it another way.

Also useful: `ssh_conn_host_info` (CPU, memory, disk, network in one call),
`ssh_cmd_history(include_internal=False)` to review what you ran on this
connection, `ssh_host_disconnect` when finished.

Adding a host: check `ssh_host_list` first (it may already exist). If you must
call `ssh_conn_add_host`, warn the user the credentials pass through the
conversation and that adding the host to the config file themselves avoids
that. To change one field later, use `ssh_host_update`, not remove + add.

## Running commands: `ssh_cmd_run` or `ssh_task_launch`?

| Situation | Use |
|---|---|
| Quick command, expected to finish in under ~a minute (`df -h`, `systemctl status x`, `git pull`) | `ssh_cmd_run` |
| Long or quiet work: package installs, `docker pull`, builds, backups, big downloads, anything that might take minutes | `ssh_task_launch` |
| Must survive a disconnect / reconnect | `ssh_task_launch` (cmd handles die with the connection) |
| Long but you want to watch it and maybe stop it | `ssh_cmd_run` with `wait_timeout`, then poll |

**`ssh_cmd_run` essentials** (full detail: [references/command-execution.md](references/command-execution.md)):

- A single call never blocks longer than the server's wait cap (default 50 s).
  Past that you get a handoff, not a result.
- `status` is `success`, `command_failed` (non-zero exit - read `stderr`),
  `io_timeout` / `wait_timeout` (still running - poll), `runtime_timeout`
  (kill attempted), `cwd_not_found`, `sudo_required`, `busy`, or `error`.
- After a handoff, loop `ssh_cmd_check_status(handle_id=<id>, wait_seconds=5-30)`
  until `completed`, `killed`, or `completed_exit_code_unknown`. Read output
  with `ssh_cmd_output(handle_id=...)`. Stop it with `ssh_cmd_kill`.
- The response carries the handle as `handle_id` (and as `id`, same value); pass
  it to the follow-up tools as `handle_id`.
- `output` (stdout) and `stderr` are separate. Check `stderr` even on `success`.
  On `command_failed`, server versions up to 1.7.0 name stdout `stdout` instead
  of `output`; later versions return both.
- Output is capped inline at ~32 KB per stream; if `output_truncated` is true,
  page with `ssh_cmd_output(start_line=...)` or redirect to a file.
- `runtime_timeout` is the only knob that kills. Set it generously as a safety
  net, never as a way to "wait less".

**`ssh_task_launch` essentials:** returns a PID and log paths immediately.
Check liveness with `ssh_task_status(pid)`, read progress with
`ssh_file_read(stdout_log)` (or `tail` via `ssh_cmd_run` on no-SFTP hosts),
stop with `ssh_task_kill(pid)`. It reports liveness only, not the exit code -
if you need the exit code, append `; echo "EXIT:$?"` to the command (POSIX
shells) and read it from the log. **To wait for a task**, call
`ssh_task_status(pid, wait_seconds=30)` until `running` is false, then read the
log (`wait_seconds` needs server 1.7.1+; on an older server call it without, a
few times). Don't wait through `ssh_cmd_run` - no `sleep 45; ps -p PID`, no
`while kill -0 ...` loop: the status tool is the one that waits. One status
call at a time; parallel waits on the same PID gain nothing.

## Files

Pick by intent (detail and workflows: [references/files-and-transfers.md](references/files-and-transfers.md)):

| Want to | Tool |
|---|---|
| Read a file | `ssh_file_read` (SFTP; Unicode-safe everywhere) |
| Find where something is in a file | `ssh_file_find_lines_with_pattern` |
| See lines around a match before editing | `ssh_file_get_context_around_line` |
| Change / insert / delete specific lines | `ssh_file_replace_line`, `ssh_file_replace_line_multi`, `ssh_file_insert_lines_after_match`, `ssh_file_delete_line_by_content` |
| Create or fully rewrite a file | `ssh_file_write` (`create_dirs=True`, `mode=0o644`, `use_sudo=True` as needed) |
| Back up before editing | `ssh_file_copy(append_timestamp=True)` |
| Local machine <-> remote | `ssh_file_transfer` (one file), `ssh_dir_transfer` (a folder) |
| Remote -> remote | `ssh_file_copy`, `ssh_dir_copy`, `ssh_file_move` |
| Find files by name / by content | `ssh_dir_search_glob` / `ssh_dir_search_files_content` |
| List a directory | `ssh_dir_list_files_basic` (names) or `ssh_dir_list_advanced` (metadata, recursive) |

Safe edit of a config file: back up -> find the line -> view context -> edit
with a line tool -> validate with the service's own checker (`nginx -t`,
`sshd -t`, `visudo -c`, `systemd-analyze verify`) -> only then reload. The line
tools require `match_line` to match **exactly one** line (literal, trimmed);
on zero or multiple matches they refuse instead of guessing.

## Platform quirks (the short list)

Full detail: [references/platforms.md](references/platforms.md).

- **Windows:** `ssh_cmd_run` and `ssh_task_launch` run under **cmd.exe**, not
  PowerShell - wrap PowerShell explicitly:
  `powershell -NoProfile -Command "Get-Service | Where Status -eq Running"`.
  No sudo exists (connect as an Administrator instead). `cwd=` is not
  supported. Command output that contains non-ASCII text is garbled by the
  console code page - read files with `ssh_file_read`, never `type` /
  `Get-Content`. Archives are `.zip`.
- **macOS:** BSD userland (`stat -f`, no `find -printf`, `sed -i ''`); the
  tools handle this for you, but your own `ssh_cmd_run` commands must use BSD
  syntax.
- **BusyBox / Alpine / OpenWrt, FreeBSD (`flex`):** may lack bash, sudo, GNU
  flags. Write POSIX `sh`. The connect response says what is missing.
- **No SFTP** (OpenWrt/Dropbear, Synology DSM): every SFTP-based tool
  (`ssh_file_read/write/stat`, line edits, transfers, basic listing) returns a
  clear "SFTP is not available" error. Use `ssh_cmd_run` with `cat`,
  `ls -la`, `printf ... > file`, `sed`. Shell-based tools keep working.

## Long-running tools other than commands

Transfers, archive extraction, big searches, and even `ssh_conn_connect` can
return `status: "in_progress"` with a `handle_id` when they outlast the wait
cap. Poll that handle with `ssh_cmd_check_status` - it reports `progress`
(stage, bytes, percent) and the tool's full `result` when done. Only one such
operation runs at a time; a second call gets `busy` naming the one in flight.

## When something goes wrong

See [references/troubleshooting.md](references/troubleshooting.md) for error
-> cause -> fix. The usual suspects: `busy` (another call is still waiting -
poll it), `not_found` handle (you reconnected; cmd handles don't survive),
`sudo_required` (no elevation - run `ssh_conn_verify_sudo`), a "SFTP is not
available" error (use shell commands), a connection that died while idle
(`ssh_conn_is_connected`, then reconnect).

## Reporting back to the user

Say which host you acted on, what you changed (file + before/after line, or the
command run), where backups are, and anything you did **not** verify. If a
command was handed off and you stopped polling, say it may still be running and
give the handle id or PID.

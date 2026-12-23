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

This skill is for cygnus-ssh-mcp **2.0 or later** (a Python package of that
name on PyPI). You can tell from the tools: in 2.0 `ssh_cmd_run` has a required
`host` parameter. On an older server (no `host` parameter) there is one
connection at a time and `ssh_conn_connect` switches it; leave `host` out there.
If its tools are not available, the server isn't installed or isn't connected: tell the user, so they can install it and add it to their MCP client
config. Don't install it yourself, and don't fall back to running `ssh` from a
local shell unless the user asks for that.

## Golden rules

1. **Never read the host config file** - not with a file tool, not with a
   shell, not with `ssh_file_read`, not to check a name or debug a login. It
   holds every host's passwords in plaintext. By default it is
   `~/.mcp_ssh_hosts.toml` or `./mcp_ssh_hosts.toml`; the server may use another
   file, and the rule covers whichever file `ssh_host_list` names as
   `config_path`. Everything you need from it comes from the tools: host names,
   aliases and descriptions from `ssh_host_list`; changes through
   `ssh_conn_add_host`, `ssh_host_update`, `ssh_host_remove`,
   `ssh_host_use_config`. None of them ever return stored credentials. If
   something can only be settled by looking at the file, ask the user to look.
2. **Connect first, then name the host on every call.** Several connections
   can be open at once and there is no "current" host: every tool that acts on
   a machine takes a required `host` (the alias or `user@host` you connected
   with). `ssh_conn_connect(host)` opens a connection and leaves the others
   open; nothing connects on its own. Before a change, look at the `host` you
   are about to pass - it is the only thing that decides where the command
   runs. Every result says where it ran in `ran_on`.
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
2. `ssh_conn_connect(host=<alias or user@host>)`, once per host you need -
   the response has `use_as_host` (pass exactly that as `host` from now on)
   and tells you `os_type` (`linux`, `macos`, `windows`, or `flex` for BSD/other POSIX), the
   OS version, and for linux/flex the `capabilities` and
   `capability_warnings`. **Read the warnings** - they tell you up front if the
   host lacks SFTP, bash, sudo, or GNU tools, and which tools will refuse.
3. If you will need root: `ssh_conn_verify_sudo(host)` before the first
   `use_sudo=True`. Sudo works with passwordless sudo on the host, or with the
   host's own `sudo_password` in the hosts file. **The login password is never
   used for sudo** (it was before server 2.0). If the answer has
   `usable_now: false`, or a tool answers `sudo_required`, nothing was run:
   stop and read the note. Don't retry, don't guess a password, and don't ask
   for it in the chat. Ask the user to add or correct `sudo_password` in the
   hosts file the note names; `ssh_host_update(host=..., sudo_password=...)`
   also works and applies from the next command, but puts the password in
   this conversation.

Working on several hosts: connect each one once and keep them open; don't
disconnect and reconnect to switch. `ssh_conn_status()` (no host) lists what is
open - use it when you are unsure, e.g. after your context was compacted. A
call without `host`, to a host that isn't connected, or to an unknown name
fails and runs nothing; the error lists the open connections. Connecting to a
host that is already connected is harmless (`already_connected: true`). At
most 8 connections are open at a time.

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

Also useful: `ssh_conn_host_info(host)` (CPU, memory, disk, network in one
call), `ssh_cmd_history(include_internal=False)` to review what you ran (all
hosts, or one with `host=`), `ssh_host_disconnect(host)` when finished with a
host - without `host` it closes **all** connections.

Adding a host: check `ssh_host_list` first (it may already exist). If you must
call `ssh_conn_add_host`, warn the user the credentials pass through the
conversation and that adding the host to the config file themselves avoids
that. To change one field later, use `ssh_host_update`, not remove + add.

## Running commands: `ssh_cmd_run` or `ssh_task_launch`?

| Situation | Use |
|---|---|
| Quick command, expected to finish in under ~a minute (`df -h`, `systemctl status x`, `git pull`) | `ssh_cmd_run` |
| Long or quiet work: package installs, `docker pull`, builds, backups, big downloads, anything that might take minutes | `ssh_task_launch` |
| Must survive a disconnect / reconnect | `ssh_task_launch` (cmd handles die with their connection) |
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
  it to the follow-up tools as `handle_id`. Those three tools take no `host`:
  a handle is unique across all connections and finds its own.
- `output` (stdout) and `stderr` are separate. Check `stderr` even on `success`.
- Output is capped inline at ~32 KB per stream; if `output_truncated` is true,
  page with `ssh_cmd_output(start_line=...)` or redirect to a file.
- `runtime_timeout` is the only knob that kills. Set it generously as a safety
  net, never as a way to "wait less".

**`ssh_task_launch` essentials:** returns a PID and log paths immediately.
Check liveness with `ssh_task_status(host, pid)`, read progress with
`ssh_file_read(host, stdout_log)` (or `tail` via `ssh_cmd_run` on no-SFTP hosts),
stop with `ssh_task_kill(host, pid)`. It reports liveness only, not the exit code -
if you need the exit code, append `; echo "EXIT:$?"` to the command (POSIX
shells) and read it from the log. **To wait for a task**, call
`ssh_task_status(host, pid, wait_seconds=30)` until `running` is false, then read the
log. A PID belongs to the host the task was launched on (`ran_on` in the launch
result): pass that same `host` to the status and kill tools. Don't wait through `ssh_cmd_run` - no `sleep 45; ps -p PID`, no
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
| Back up before editing | `ssh_file_copy(host, append_timestamp=True)` |
| Local machine <-> remote | `ssh_file_transfer` (one file), `ssh_dir_transfer` (a folder) |
| Copy / move within one host | `ssh_file_copy`, `ssh_dir_copy`, `ssh_file_move` |
| From one host to another | download from the first, upload to the second (see below) |
| Find files by name / by content | `ssh_dir_search_glob` / `ssh_dir_search_files_content` |
| List a directory | `ssh_dir_list_files_basic` (names) or `ssh_dir_list_advanced` (metadata, recursive) |

**Between two hosts** there is no direct tool; go through the local machine:
1. `ssh_file_transfer(host=A, direction="download", ..., create_dirs=True)` to a
   local temporary file;
2. `ssh_file_transfer(host=B, direction="upload", ..., create_dirs=True)`, with
   the default `line_endings="keep"` for an exact copy;
3. compare checksums on both hosts (`sha256sum` on Linux, `sha256 -q` on
   FreeBSD/macOS, `Get-FileHash` on Windows);
4. only then, for a move, delete the source; delete the local temporary file.
For a folder use `ssh_dir_transfer` both ways (the download lands in
`local_path/<folder name>`). From a host without SFTP, read small text with `cat`
through `ssh_cmd_run` and write it with `ssh_file_write`; don't do that with
large or binary files.

If a tool named here isn't offered (the server can be started with a subset of
its tools), do the step with `ssh_cmd_run`.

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
(stage, bytes, percent) and the tool's full `result` when done. One such
operation runs at a time **per host**; a second one on the same host gets
`busy` naming the one in flight. Other hosts are not held up, so you can work
on one while another is busy.

## When something goes wrong

See [references/troubleshooting.md](references/troubleshooting.md) for error
-> cause -> fix. The usual suspects: `busy` (another call on that host is still waiting - poll it), "Not connected
to X" (call `ssh_conn_connect(host=X)`; nothing ran), `not_found` handle (its
connection was closed, lost or reopened; cmd handles don't survive that),
`sudo_required` (no elevation - run `ssh_conn_verify_sudo`), a "SFTP is not
available" error (use shell commands), a connection that died while idle
(`ssh_conn_is_connected(host)`, then reconnect that host; the others are not
affected).

## Reporting back to the user

Say which host you acted on (`ran_on`), what you changed (file + before/after line, or the
command run), where backups are, and anything you did **not** verify. If a
command was handed off and you stopped polling, say it may still be running and
give the handle id or PID.

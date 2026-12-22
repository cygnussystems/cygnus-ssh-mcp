# Troubleshooting

Symptom -> likely cause -> what to do.

## Connection and hosts

| Symptom | Cause | Do |
|---|---|---|
| Host not found on connect | Wrong alias, or a different config file is active | `ssh_host_list` (check `config_path`); `ssh_host_use_config()` with no argument restores the default file |
| Auth failure | Wrong/rotated password, key not authorized | Ask the user; fix with `ssh_host_update` - never read the config file |
| "Host key ... has changed" | Host reinstalled / keys regenerated - or the connection is being intercepted | Stop. Tell the user both fingerprints from the error; they check the key on the host. If the new key is right, the user removes the host's old line from the known-hosts file named in the error. Don't switch `host_key_policy` to `off` yourself |
| "doesn't match its pinned fingerprint" | As above, or the pin was entered wrongly | Stop and tell the user, as above. Editing a known-hosts file does not help: a pin is checked first. If the presented key is right, the pin is replaced or cleared with `ssh_host_update` - on the user's say-so, not yours |
| "not in any known-hosts file and host_key_policy is 'strict'" | First connect to a host set to `strict` | Tell the user the presented fingerprint; they pin it (`ssh_host_update host_key_fingerprint=...`) after checking it on the host |
| Connect succeeds, every command rejected | Device allows login but no shell (e.g. Synology SRM router, restricted vendor CLI) | Nothing to fix from here; tell the user the account has no shell access |
| Tools worked earlier, now error | That host's connection died while idle (firewall/NAT timeout, host reboot) | `ssh_conn_is_connected(host)` (real round trip), then `ssh_conn_connect(host)` again. Other open connections are not affected |
| "Not connected to X ... nothing was run" | The host was never connected in this session, or its connection was closed or lost | `ssh_conn_connect(host=X)`, then repeat the call |
| "needs 'host'" | The call named no host (required since 2.0) | Add `host`; `ssh_conn_status()` lists the open connections |
| "Unknown host 'X'" | Not an open connection and not a configured host: a typo, or another name for it | `ssh_conn_status()` and `ssh_host_list`; pass the alias or `user@host` exactly |
| "connections are open, which is the limit" | 8 connections are open | `ssh_host_disconnect(host)` on one you no longer need |
| `ssh_conn_add_host` returns an error with `existing_config` | That `user@host` already exists | Use it via `ssh_conn_connect`, or change fields with `ssh_host_update` |
| Acting on the wrong machine | The call named the wrong `host` | The command runs where `host` says, nowhere else: check `ran_on` in the result, and `ssh_conn_status()` for what is open. Before a risky change, read the `host` you are passing |

## Commands

| Symptom | Cause | Do |
|---|---|---|
| `status: busy` | Another tool call on the same host is still waiting in the foreground | Poll the handle it names with `ssh_cmd_check_status`, then retry. Other hosts are free meanwhile |
| `io_timeout` on something that should be quick | It is waiting for input (password, `[Y/n]`, pager) | `ssh_cmd_kill`, rerun non-interactively (`-y`, `--no-pager`, `DEBIAN_FRONTEND=noninteractive`) |
| `io_timeout` / `wait_timeout` on long work | Normal - it's still running | Poll `ssh_cmd_check_status`; don't rerun. Next time use `ssh_task_launch` |
| `wait_capped: true` | You asked to wait longer than the server's cap (default 50 s) | Expected. Poll the handle |
| `not_found` for a handle | A handle lives in its connection: that one was closed, lost or reopened. Or the number is a PID | Verify the effect directly (service state, file contents, `ps`); for a PID use `ssh_task_status(host, pid)` |
| `cwd_not_found` | The `cwd` directory doesn't exist | Nothing ran. Fix the path |
| `cd` "didn't work" | Each call is a new process | Chain `cd dir && cmd` or use `cwd=` |
| `command not found` for something installed | Non-interactive shells don't load the profile; PATH is shorter | Use the full path (`/usr/local/bin/x`, `/opt/homebrew/bin/x`), or `bash -lc '...'` |
| `success` but there's text in `stderr` | Warnings/progress go to stderr | Read it; it's often relevant |
| Output cut off | Inline cap ~32 KB per stream | `ssh_cmd_output(handle_id, start_line=...)` or redirect to a file |
| Garbled non-ASCII text on Windows | Console code page | Read files with `ssh_file_read`; keep printed output ASCII |
| PowerShell syntax error on Windows | Commands run under cmd.exe | `powershell -NoProfile -Command "..."` |

## Sudo

| Symptom | Cause | Do |
|---|---|---|
| `sudo_required` | No usable elevation (no sudo, no or wrong `sudo_password`, not in sudoers). The login password is never used for sudo | Read the message; `ssh_conn_verify_sudo`; ask the user to add `sudo_password` to the host's entry (or set it via `ssh_host_update`: it applies from the next command) |
| Windows + `use_sudo=True` errors | Windows has no sudo | Reconnect with an Administrator account |
| BusyBox / Alpine: no sudo | Not installed, or `doas` only | Connect as root if the user agrees, or skip privileged steps |

## Files

| Symptom | Cause | Do |
|---|---|---|
| Line tool: "matches 0 lines" | Text differs (whitespace inside the line, tabs, comment marker) | `ssh_file_find_lines_with_pattern` and copy the exact line |
| Line tool: "matches N lines" | Not unique | Use a longer unique line, `insert_lines_after_match` on a unique neighbor, or rewrite with `ssh_file_write` |
| "SFTP is not available on this host" | No SFTP, or a chrooted one (OpenWrt, Synology DSM) | Use shell commands; see platforms.md, "Hosts without usable SFTP" |
| `ssh_file_write` returns `success: false` | Missing parent dir or no permission | `create_dirs=True` and/or `use_sudo=True` |
| Permission denied reading | Root-only file | `ssh_cmd_run(host, "cat f", use_sudo=True)` |
| `ssh_dir_delete` "deleted" nothing | `dry_run` defaults to `True` | Review the preview, then pass `dry_run=False` |
| `ssh_dir_list_advanced` refuses | BusyBox `find` without `-printf` | Use the fallback named in the error |
| Archive extract fails on Linux with a `.zip` | Linux extractor handles tar only | Unzip with `ssh_cmd_run(host, "unzip ...")` if installed |
| Transfer returns `in_progress` | Large file | Poll `ssh_cmd_check_status(handle_id)` for `progress` |

## Background tasks

| Symptom | Cause | Do |
|---|---|---|
| `ssh_task_status` says `exited` - but did it work? | Status is liveness only | Read the log; record `echo EXIT:$?` in the command next time |
| Log file empty | Program buffers output when not on a TTY | `stdbuf -oL cmd`, `python -u`, or wait until it exits |
| Killed task's child keeps running | Started with sudo, killed without sudo | `ssh_task_kill(host, pid, use_sudo=True)` (kills the process group) |

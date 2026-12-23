# Changelog

## 2.0.0 - 2026-12-23

Several connections at once, and a host on every call. **This release breaks existing
callers**: see "Upgrading from 1.x" below. It comes from a five-week field report (one
admin project, 440 calls), where every third command meant closing one connection and
opening another, and each switch was a chance to act on the wrong machine.

### Changed (breaking)

- **Connections stay open side by side.** `ssh_conn_connect` opens a connection to a
  host and leaves the others open, up to 8. It used to close the previous one.
  Connecting to a host that is already connected returns its information again
  (`already_connected: true`) and does not reconnect.
- **Every tool that acts on a remote machine requires `host`**: the alias or
  `user@host` key the host was connected with. There is no "current host" any more, so
  a call can't land on whichever machine happens to be connected. The host must have
  been connected with `ssh_conn_connect` first; nothing connects on its own. A call
  without `host`, to an unknown host, or to one that isn't connected fails, says which
  connections are open, and runs nothing.
- **The parameter is called `host` everywhere**, also on `ssh_conn_connect`,
  `ssh_host_update` and `ssh_host_remove` (was `host_name`, which is still understood).
- **`ssh_conn_status` without a host lists the open connections** (host, key, alias,
  user, address, OS type, since when, busy with what). With a host it returns that
  connection's details, as before.
- **`ssh_host_disconnect` takes a host**, and without one closes all connections. Its
  result has `disconnected_from` (now a list) and `still_open`.
- **`ssh_conn_is_connected` takes a host.**
- **One operation at a time per host**, where it was one for the whole server: a long
  transfer on one host no longer blocks a command on another. A second operation on the
  same host still answers `busy`.
- **Command handles are unique across connections**, so `ssh_cmd_check_status`,
  `ssh_cmd_output` and `ssh_cmd_kill` need no host. `ssh_cmd_check_status` no longer
  takes a PID in place of a handle: use `ssh_task_status(host, pid)`.
- **`ssh_cmd_history` and `ssh_cmd_clear_history` cover all open connections**, or one
  with `host`. History entries name their host.
- **The login password is no longer used for sudo.** Up to 1.7.x a host with a
  `password` and no `sudo_password` had its login password sent to sudo, so storing a
  password to log in also granted root wherever that user may use sudo. Now sudo with a
  password needs the host's own `sudo_password`; passwordless sudo works as before.
  (1.7.0 announced an opt-in setting for the old behaviour; there is none - write the
  password in both fields.) A host that relied on it answers `sudo_required`, runs
  nothing, and says which line to add; `ssh_conn_verify_sudo` reports
  `usable_now: false` with the same note. `ssh_conn_add_host` no longer copies
  `password` into `sudo_password`. A `sudo_password` set with `ssh_host_update` applies
  to an open connection from its next command. A rejected sudo password now says so,
  instead of the text for a missing one.

### New

- **`ran_on` in every remote tool's result**: the host the call ran on.
- **`use_as_host` and `open_connections` in the connect result.**
- **Tool groups.** `--tools` or `MCP_SSH_TOOLS` offers a subset of the 46 tools, for
  clients that load every tool description up front: `core` (always on, 20 tools:
  connecting, host settings, commands, background tasks, file transfer), `history`,
  `files`, `dirs`, `archives`. The default is `all`.
- **A lost connection affects only its host.** The others stay open, and the error
  names the host to reconnect.
- **`ssh_host_remove` accepts an alias** as well as the `user@host` key.
- **Host names are matched by one rule everywhere**: exactly, then ignoring case and
  surrounding spaces when only one host can be meant. An unknown name gets "Did you
  mean ...?" with the nearest configured hosts; a bare address is suggested, not accepted.
- **A PID belongs to its host.** `ssh_task_status` warns, and `ssh_task_kill` refuses,
  when the PID was launched with `ssh_task_launch` on another open connection.
- **`create_dirs` on `ssh_file_transfer`**, and its errors for a missing file or folder
  now say which side it is on (the local machine or the named host).
- **Values from a fixed list ignore case** (`line_endings="LF"`).

### Also fixed

- **A failed download no longer empties the local file.** `ssh_file_transfer` with a
  remote file that does not exist left an existing local file at 0 bytes, or an empty
  new one. A download now goes to a temporary file beside the target and replaces it
  only when complete; on failure nothing is left behind, including folders that
  `create_dirs` had made. This was also the case in 1.x.
- **A wrong `sudo_password` is reported as that everywhere.** `ssh_conn_verify_sudo`
  answered as if the host had no sudo (`available: false`); it now says
  `available: true`, `requires_password: true`, `usable_now: false` with a note.
  `ssh_task_launch` showed sudo's raw "Sorry, try again."; it now gives the same
  "sudo rejected the sudo_password" message as `ssh_cmd_run`.
- **`has_sudo` in the connection info says whether the host has sudo.** It used to say
  whether a sudo password was configured, so it was `false` on a host with passwordless
  sudo. The new `sudo_password_configured` says the other thing.
- **Sudo messages name the hosts file in use**, so nobody is sent to the default path
  when the server runs with `--config`.
- **A value that is not in a parameter's fixed list** (`line_endings="unix"`) gets a
  sentence that lists the allowed values, not the raw validation error.
- **A connect that fails no longer blames another host.** With a connection open,
  `ssh_conn_connect` to an unreachable host answered "CONNECTION_LOST: the SSH
  connection to <the previous host> is gone - reconnect to <the previous host>". It now
  reports the failed connect and names the host it was for.
- **A `keyfile` setting that is not a file is caught, and its value is never shown.** A
  value in the hosts file that was not a key path was handed to the SSH library and came
  back in the error text - a problem when a password had been typed into the wrong
  field. The server now checks that `keyfile` is an existing file before connecting, and
  `ssh_conn_add_host` and `ssh_host_update` refuse a
  key file that does not exist.
- **A call with wrong parameter names never repeats the values that were sent.** The
  validation error used to quote the arguments, which for `ssh_conn_add_host` could
  include a password.

### Also new

- **`line_endings` on `ssh_file_transfer`**: `"lf"` or `"crlf"` converts a text file on
  the way; the default `"keep"` transfers it unchanged. A file edited on Windows no
  longer needs a `sed` on the host after every upload. Binary files are never converted.
- **A warning when CRLF text goes to a Linux or macOS host unchanged**, from
  `ssh_file_transfer` and `ssh_dir_transfer` (which also counts the files).

### Also changed

- **Parameter names a model guesses are understood.** `host_name` or `host_alias` for
  `host`, `username` for `user`, `hostname` for `host`, `key_path` for `keyfile`,
  `cmd` for `command`, `sudo` for `use_sudo`, `file_path` for `path` and the like are
  accepted when only one parameter of that tool can be meant. The tools' schemas are
  unchanged. A name that can't be resolved gets an error that lists the tool's real
  parameters; `timeout` on `ssh_cmd_run` gets an explanation of its three timeouts.

### Upgrading from 1.x

| 1.x | 2.0 | What to change |
|---|---|---|
| Tools act on the one open connection | Every remote tool needs `host` | Add `host="<alias>"` to each call |
| `ssh_conn_connect` closes the previous connection | It keeps it | Call `ssh_host_disconnect(host=...)` when you want one closed |
| `ssh_conn_connect(host_name=...)` | `ssh_conn_connect(host=...)` | Rename (the old name still works) |
| `ssh_conn_status()` returns the connection's details | It lists the open connections | Pass `host` for the details |
| `ssh_host_disconnect()` closes the connection | It closes all of them | Pass `host` to close one; `disconnected_from` is a list |
| `ssh_conn_is_connected()` | `ssh_conn_is_connected(host=...)` | Add `host` |
| `ssh_cmd_check_status(handle_id=<pid>)` worked for a task | `not_found` | `ssh_task_status(host, pid, wait_seconds=...)` |
| A host's login `password` was used for sudo when it had no `sudo_password` | It never is | Add `sudo_password = "..."` to each host where `use_sudo` needs a password |

The Agent Skill shipped with 2.0 is written for 2.0; the 1.7.1 release has the skill for
1.x servers.

### Testing

- 284 unit tests (96 new since 1.7.1): parameter names, line endings, connect failures,
  several connections with fake hosts, tool groups.
- A new integration test opens two real hosts at once.
- A black-box round by an LLM tester: 53 agent runs on two models, with and without
  the skill, over 26 scenarios with up to three hosts open. No call went to a host other
  than the one meant. Its findings are the per-host PID check, the host-name rule, the
  transfer errors and the skill's host-to-host recipe.
- The existing integration suites run unchanged in what they check: a test-only helper
  supplies `host` for their calls, which is how they show that work on a single host
  behaves as before.

## 1.7.1 - 2026-12-20

Fixes from the first test of the Agent Skill with fresh agents.

### Fixed

- **A failed command's response has the same fields as a successful one.**
  `ssh_cmd_run` with status `command_failed` named the command's output `stdout`,
  where every other status (and the tool's own description) says `output`, and it had
  no `pid`, `start_time` or `end_time`. It now has all of them; `stdout` is still
  there with the same content, so nothing that read it breaks.
- **A host-key pin mismatch gives advice that works.** The refusal suggested removing
  the host's line from a known-hosts file, which cannot help: a pin is checked
  whatever those files say. It now says to replace or clear the pin, and names the
  key the host presented.
- **`use_sudo` on a host without sudo answers `sudo_required`**, as documented, and
  says why: sudo isn't installed, and when you are connected as root, that the
  command can simply run without `use_sudo`. It used to answer `error` with "Failed
  during sudo pre-check". The same goes for a missing sudo password.
- `has_sudo` in the connection info is `false` on a host that has no `sudo` at all
  (for example a root login on a router). It used to say `true` there, next to
  `capabilities.sudo: false`.

### New

- **`ssh_task_status` can wait.** `wait_seconds=30` waits up to that long for the
  process to exit and returns as soon as it has, so an agent can wait for a
  background task without running `sleep` on the host.

### Changed

- `ssh_host_update`'s description now carries the same host-key warning as
  `ssh_conn_add_host` and lists its invalid-value errors.
- **Agent Skill:** how to wait for a background task; a list-then-delete recipe for
  "older than N days" clean-ups; the two host-key refusals and their different fixes;
  the handle field is described as it is now.

### Testing

- New unit tests check the tools against their own descriptions, with no host needed:
  the fields of every completed `ssh_cmd_run` response, the statuses the description
  lists, the no-sudo explanation in all three tools that give it, `has_sudo` against
  the capability probe, the `ssh_task_status` wait, the host-key warnings and
  invalid-value errors, and `--config ~/...`.

## 1.7.0 - 2026-12-20

A security and supply-chain release. The aim: an agent with SSH access should only
connect to the hosts you meant, clients should be able to tell reading from changing,
and nothing the server depends on should carry a known vulnerability.

### Security

- **Host keys are verified.** Every connection used to accept any host key (paramiko's
  `AutoAddPolicy`), so a man-in-the-middle could impersonate a host. Now the first
  connection to a host records its key in `~/.mcp_ssh_known_hosts` and later
  connections refuse a different key. New per-host settings: `host_key_policy`
  (`accept-new`, the default; `strict`; or `off`, the old behaviour) and
  `host_key_fingerprint` (pin a `SHA256:...` key). `~/.ssh/known_hosts` is read but
  never written. A refusal names both fingerprints and how to fix it.
  `MCP_SSH_HOST_KEY_POLICY` and `MCP_SSH_KNOWN_HOSTS` change the defaults.
- **The sudo password no longer appears on a command line.** A `use_sudo` command
  used to be run as `printf '<password>' | sudo -S ...`, so while it ran, any user on
  the host could read the password from the process list, and the server wrote it to
  its own log (which Claude Desktop saves to a file). The password is now written to
  `sudo`'s input over the SSH channel instead. The launcher script of a sudo
  `ssh_task_launch` is sent the same way. If you used a sudo password with an earlier
  version on a host shared with other users, or kept old server logs, change that
  password and delete the logs.
- **Archive extraction stays inside its destination.** `ssh_dir_transfer` downloads
  unpack a remote archive on the local machine; a crafted archive (`../` paths,
  absolute paths, links pointing outside) could write anywhere the server's user
  could. Such archives are now refused.
- **Tool annotations.** Every tool declares `readOnlyHint`, `destructiveHint`,
  `idempotentHint`, `openWorldHint` and a `title`, so MCP clients can skip
  confirmation for reads and ask before commands, deletes and overwrites.
- **Dependencies.** fastmcp 3.4.13+ (fixes GHSA-gpgx-58w2-xwwf and the other 3.x
  advisories), paramiko 5 (fixes CVE-2026-44405), upper bounds on every runtime
  dependency, and a committed `uv.lock`. CI runs `pip-audit` against it.
- **`SECURITY.md`** with a reporting channel and the threat model; a **Security model**
  section in the README.

### Changed

- The server starts even when it can't create its hosts file (read-only or missing
  home directory, sandboxes): it logs a warning and runs with no hosts, instead of
  failing at import. The hosts file is now created with mode `0600` from the start.
- **The cygnus-ssh Agent Skill ships with each release** as
  `cygnus-ssh-skill-<version>.zip`, and lives in `skills/cygnus-ssh/` in the source
  tree. It now covers host-key refusals and client approval prompts.
- Releases publish to the official MCP Registry automatically (`server.json`), so
  registry mirrors stop showing an old version.

### Fixed

- **Python 3.10.** The package declares `requires-python >=3.10`, but since
  1.1.0 it has failed at import there (`datetime.UTC` and `typing.Self` are 3.11+). It
  now imports and passes its unit tests on 3.10, which CI checks.
- A host entry without `port` now uses 22. It used to be skipped without the host
  tools saying why, although the docs called `port` optional.
- `--config ~/hosts.toml` works when the client passes the argument without a shell
  (as MCP clients do): `~` is expanded by the server.
- The `Documentation` link on PyPI pointed at a branch that doesn't exist; it now goes
  to the docs site. The docs listed a `LOG_LEVEL` variable the server never read.
- **Docs reviewed against the code.** The host-file examples in the docs used
  unquoted section names (`[user@host]`), which is not valid TOML and made the whole
  file fail to load; they are quoted now, as is the template in a newly created
  hosts file. The tools reference gained the missing parameters and the rules shared
  by all tools (hand-off, one operation at a time, lost connections); the logging
  page now describes what the server really does; the command guide explains that
  each command is a fresh process and how `cwd` works.

### Deprecated

- When a host has no `sudo_password`, its login password is still used for sudo. 2.0
  will make that opt-in (`sudo_reuse_login_password = true`). Set `sudo_password`
  explicitly to be unaffected.

### Testing

- CI on every push: ruff, the unit tests on Python 3.10-3.13 (plus Windows and macOS),
  and the dependency audit. The README badge now shows the real result.
- New unit tests: host-key policies against an in-process SSH server, archive path
  traversal, tool annotations, clean start in an empty home, and the skill package.

## 1.6.1 - 2026-09-29

Two fixes found by running the test suite from every client platform (Windows, macOS, Linux)
against every target, rather than from a Windows client only.

### Fixed

- **A result is no longer lost when the client gives up on a request.** If a tool finished
  after the client had already timed out on the request (but within the server's wait
  cap), the result went nowhere, and `ssh_cmd_check_status` could no longer find the
  operation. Finished operations now stay collectable (the last 50). The ones that were
  returned normally don't clutter `ssh_cmd_history`.
- **Windows targets when the server runs on macOS or Linux.** Remote paths were split by
  the local machine's rules, which don't know `\` as a separator. As a result,
  `ssh_file_write` with `create_dirs` failed ("SFTP put failed: No such file"). Remote paths
  are now always handled by the target's rules. This covers parent directories, temporary
  file names, `append_timestamp` copies and archive sources.

### Testing

- The cross-platform test matrix (`testing_matrix/`) works again with 1.6.0's long-operation
  hand-off, and all three runner machines are verified.

## 1.6.0 - 2026-09-28

The theme of this release: any MCP client, with any model, should get correct answers
without having to work around the server. Long operations no longer freeze the server or
lose their result. Output is never silently cut off. Every tool either gives the right
answer or a clear error that says what to do instead, including on routers, NAS boxes and
BusyBox systems.

### New

- **Long-running tools hand off instead of freezing.** Every tool now runs in its own worker
  thread. A call that outlasts the per-call wait cap (default 50 s, `--max-wait` /
  `MCP_SSH_MAX_WAIT`) returns `in_progress` with a handle; poll it with
  `ssh_cmd_check_status`. Status tools keep answering in the meantime. Before, an
  archive, transfer or search that took longer than the client's ~60 s limit lost its
  result and blocked every other call.
- **Progress reporting** for long operations: transfers, archives, searches and copies.
- **Large output is kept and pageable.** Up to 2 MB per stream is retained (`--max-output` /
  `MCP_SSH_MAX_OUTPUT`) and the last ~32 KB is returned inline, with
  `output_truncated`/`stderr_truncated` flags. `ssh_cmd_output(start_line=...)` pages the
  rest. Output used to be silently cut to 100 lines.
- **Dead connections are detected** (SSH keepalive). The error names the host and says how to
  reconnect, instead of a generic failure.
- **`capabilities.sftp`.** Hosts without usable SFTP are detected at connect: either no SFTP
  subsystem (OpenWrt/Dropbear), or an SFTP that shows a different filesystem than the shell
  (Synology DSM's share-only SFTP). SFTP-based file tools then return one clear "use
  `ssh_cmd_run` instead" error rather than wrong answers.
- **`handle_id` in `ssh_cmd_run` and `ssh_cmd_history` results.** This is the name
  `ssh_cmd_check_status`, `ssh_cmd_output` and `ssh_cmd_kill` take. `id` is still returned.

### Changed

These are small changes to result shapes. No tool or parameter was removed or renamed.

- `ssh_archive_extract` returns `files_extracted`, `directories` and the first 50 file paths
  (relative to the destination), plus `extracted_files_truncated`, instead of every file
  name. An 18,000-file archive used to produce ~300 KB of JSON.
- Long operations can return `status: in_progress` (see above) where they used to block.
- Directory size (`ssh_dir_calc_size`, `ssh_dir_copy`'s `bytes_copied`) now counts regular
  files only on every platform. On Linux it also counted each directory's own size.
- `ssh_file_stat` returns `exists: null` (with the reason) when it couldn't check a path.
  `exists: false` now always means "not found".
- The `force` parameter of the line-edit tools is no longer needed and is kept only for
  compatibility.

### Fixed

**Commands and tasks**
- `ssh_cmd_run` no longer blocks the server while it waits, and never loses its handle.
- `ssh_cmd_check_status` counted at most 50 output lines.
- Sudo tasks with logs in root-owned directories silently never started, but a PID was
  still returned.
- Windows task logs lost or misrouted output for compound (`&`) commands.
- Windows commands that wrote output quickly could lose part of it.
- A failed task launch left its launcher script, which can contain the sudo password, in
  `/tmp`.
- `ssh_cmd_clear_history` now also clears finished long operations.

**Files**
- Sudo line edits on root-only files could report success without changing anything. They
  now read the file with sudo, or fail with "Nothing was changed".
- Sudo writes changed an existing file's owner to the connected user. They now keep its
  owner, group and mode.
- Line edits turned CRLF files into LF. They now keep the file's own line endings.

**Directories and archives**
- Linux and macOS `ssh_dir_copy` flattened nested files.
- `ssh_dir_transfer` now reports where files land and exact counters.
- `ssh_dir_search_files_content` failed on Linux when nothing matched.
- On Windows, content search skipped files with non-ASCII names and was slow.
- Windows path lists (delete previews, batch delete, glob search, advanced listing,
  archive extraction) garbled non-ASCII file names. The server's PowerShell scripts now
  write UTF-8.
- `ssh_archive_create` reported an error after creating the archive on hosts without
  `stat`. The size query is now best-effort.

**Platforms**
- BusyBox hosts (Alpine, OpenWrt):
  - directory size and copy now report exact bytes;
  - `ssh_dir_search_glob` now works (portable fallback for `find -printf`).
- OpenWrt: correct user, hostname and memory (was KiB labelled as MB).
- FreeBSD: `system.os_type` is `freebsd` (was `macos`), with real memory and OS
  name/version.
- Synology DSM: reports `Synology DSM` and its version, and estimates available memory on
  its older kernel.
- Windows version detection when PowerShell is the SSH default shell.
- Clean `load_avg` on macOS.
- Longer OS probes at connect, for slow hosts.

### Testing

- New `testing_limited/` suite for Alpine, FreeBSD, OpenWrt and a Synology NAS. It walks an
  everyday administration workflow and checks every tool's answer against the shell.
- Each fix above has a regression test that fails on the previous code.

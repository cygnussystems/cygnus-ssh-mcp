# Platform differences

The tools hide most platform differences. This file is about the commands
**you** write for `ssh_cmd_run` / `ssh_task_launch`, and about what each kind of
host can't do. `ssh_conn_connect` tells you the platform: `os_type` is `linux`,
`macos`, `windows`, or `flex`.

## Contents

- Linux
- macOS
- Windows
- BusyBox hosts (Alpine, OpenWrt, many routers and NAS boxes)
- `flex`: FreeBSD and other non-Linux POSIX
- Hosts without usable SFTP
- Reading the capability probe

## Linux

Full support. bash, GNU coreutils, sudo with password or passwordless
(`ssh_conn_verify_sudo` tells you which works). The sudo password is the host's
`sudo_password` from the hosts file, never the login password; without it, and
without passwordless sudo, `use_sudo=True` answers `sudo_required`. It is sent
over stdin, never on the command line. The same holds on macOS and `flex`.

## macOS

Full support. The shell is zsh or bash, the tools are BSD, so your own commands
must use BSD syntax:

| GNU (Linux) | BSD (macOS) |
|---|---|
| `stat -c '%s' f` | `stat -f '%z' f` |
| `sed -i 's/a/b/' f` | `sed -i '' 's/a/b/' f` |
| `find . -printf ...` | `find . -exec stat -f ... {} +` |
| `free -m` | `vm_stat`, `sysctl hw.memsize` |
| `ip addr` | `ifconfig` |
| `systemctl` | `launchctl` |
| `apt` / `dnf` | `brew` (usually under the user, not root) |

Apple's `/usr/bin/python3` may be old; a newer one is often in
`/usr/local/bin` or `/opt/homebrew/bin`. Non-interactive SSH sessions may not
load the user's shell profile, so Homebrew paths can be missing from `PATH` -
use full paths.

## Windows

Windows Server 2016+ / Windows 10+ with OpenSSH and PowerShell 5+. PowerShell
4 and earlier is rejected at connect.

- **Commands run under `cmd.exe`.** For PowerShell, wrap it:
  `powershell -NoProfile -Command "Get-Process | Sort CPU -Desc | Select -First 5"`.
  Inside the cmd string, quote with `"` and avoid unescaped `%`, `&`, `|`
  outside the PowerShell quotes.
- **No sudo.** `use_sudo=True` only checks whether the session is already
  elevated and errors if not. For admin work, connect with an Administrator
  account.
- **No `cwd=`.** Use `cd /d C:\path && command`, or `Set-Location` inside
  PowerShell.
- **Unicode in command output is corrupted** (console OEM code page). Read files
  with `ssh_file_read`; the content search and context tools already read over
  SFTP. If you must print text, keep it ASCII or write it to a file and read
  that.
- **`mode=` on writes and mkdir is ignored** - Windows has no Unix permission
  bits.
- **Archives are `.zip`**; `ssh_dir_copy` doesn't preserve symlinks.
- Exit codes and PIDs are reliable (the server works around OpenSSH-on-Windows
  bugs); kills take down the whole process tree.
- Task logs default to `C:\Windows\Temp\task-<pid>.log` (+ `_err.log`).
- Remember `echo EXIT:$?` is POSIX; under cmd.exe it's `echo EXIT:%ERRORLEVEL%`.

Handy commands:
```text
powershell -NoProfile -Command "Get-Service -Name W3SVC"
powershell -NoProfile -Command "Restart-Service W3SVC"
powershell -NoProfile -Command "Get-WinEvent -LogName System -MaxEvents 30 | Format-List TimeCreated,Id,Message"
powershell -NoProfile -Command "Get-CimInstance Win32_LogicalDisk | Select DeviceID,Size,FreeSpace"
```

## BusyBox hosts (Alpine, OpenWrt, many routers and NAS boxes)

They report `os_type: linux`, but the userland is minimal:

- Often **no bash** - write POSIX `sh` (no `[[ ]]`, no arrays, no `{1..5}`,
  no `source`; use `.`).
- Often **no sudo** (Alpine images may use `doas`, which isn't supported for
  elevation; OpenWrt is root-only).
- `find` without `-printf`, `stat` without `-c`, `tar` without
  `--strip-components` / `--keep-old-files`, `ps` without `-o pgid`.
  `ssh_dir_list_advanced` refuses with a clear message and a suggested fallback;
  glob search and directory size use portable forms.
- On Alpine, pass `overwrite=True` to `ssh_archive_extract`.
- Package managers: `apk` (Alpine), `opkg` (OpenWrt).
- Low RAM (some test devices have 192-256 MB): avoid big in-memory jobs.

## `flex`: FreeBSD and other non-Linux POSIX

`uname -s` answered something other than Linux/Darwin (e.g. FreeBSD, pfSense,
OPNsense). `os_subtype` names it (e.g. `freebsd`). The login shell is usually
`/bin/sh`, bash may be missing, BSD tool syntax applies (see macOS table),
packages via `pkg`, services via `service x restart` / `sysrc`. sudo works if
installed.

## Hosts without usable SFTP

Two cases: no SFTP subsystem (OpenWrt's Dropbear), or SFTP that sees a
different filesystem than the shell (Synology DSM shows only shared folders).
Both are detected at connect: `capabilities.sftp` is `false` with a warning.

Then these tools return "SFTP is not available on this host ... use
ssh_cmd_run instead": `ssh_file_read`, `ssh_file_write`, the line edit tools,
`ssh_file_transfer`, `ssh_dir_transfer`, `ssh_dir_list_files_basic`.
`ssh_file_stat` returns `exists: null` with a reason, never a false
`exists: false`.

Shell equivalents:

| Instead of | Use `ssh_cmd_run` with |
|---|---|
| `ssh_file_read` | `cat /path` |
| `ssh_file_stat` | `ls -la /path` or `wc -c < /path` |
| `ssh_dir_list_files_basic` | `ls -la /dir` |
| `ssh_file_write` | `printf '%s\n' 'line1' 'line2' > /path` |
| line edits | `sed -i 's/^old$/new/' /path` (back up first: `cp f f.bak`) |

Shell-based tools keep working: `ssh_cmd_run`, tasks, directory
search/copy/size/delete, archives.

## Reading the capability probe

For `linux` and `flex`, the connect response includes `capabilities`
(`bash`, `sudo`, `sftp`, `find_printf`, `stat_c`, `tar_strip_components`,
`ps_pgid`, `xargs_0`, `tmp_writable`, ...) and `capability_warnings` in plain
English. Only a confirmed `false` blocks a tool; a missing entry means "not
known to be missing". macOS and Windows aren't probed - they're fully
supported.

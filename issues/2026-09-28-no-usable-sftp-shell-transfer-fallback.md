# Hosts without usable SFTP (Synology, OpenWrt): move file data through the shell instead

| | |
|---|---|
| **Severity** | 🟡 Lost capability: no binary file transfers to/from hosts without usable SFTP; file tools there only say "use `ssh_cmd_run`" |
| **Status** | Open. Plan revised 2026-09-29 after researching how other tools handle this |
| **Found** | 2026-09-28, while reviewing the 1.6.0 release |
| **Affects** | Synology DSM (SFTP limited to shared folders) and OpenWrt/Dropbear (no SFTP at all). Also any server whose SFTP is jailed to a subtree, e.g. OpenSSH `ChrootDirectory` for SFTP users |
| **Test host** | `OTL9-NAS` 192.168.1.3, DS216play, DSM 7.1.1. **PRODUCTION**: work only in a scratch folder inside claude's home directory, no sudo writes, don't retry failed logins (DSM auto-block). OpenWrt: `openwrt-test` 192.168.1.39 |
| **Background** | [`_archive_/2026-09-28-synology-sftp-sees-different-filesystem.md`](_archive_/2026-09-28-synology-sftp-sees-different-filesystem.md), [`_archive_/2026-09-28-openwrt-missing-sftp-false-stat-and-fallback.md`](_archive_/2026-09-28-openwrt-missing-sftp-false-stat-and-fallback.md) |

## The situation

A Synology NAS gives two views of the same files, with different paths:

| | Shell (`ssh_cmd_run`, tasks, search, copy, archives) | SFTP (read, write, stat, transfer, line edits) |
|---|---|---|
| Root `/` | The real filesystem: `/etc`, `/tmp`, `/volume1`, ... | Only the shared folders: `home`, `music`, `photo`, `web`, ... |
| Your home | `/volume1/homes/claude` | `/home` |
| A share | `/volume1/photo` | `/photo` |
| `/tmp`, `/etc` | Exist | Not reachable |

**Before 1.6.0:** the SFTP tools worked, but only with SFTP-style paths (`/home/notes.txt`,
`/photo/x.jpg`). The real paths the shell reports failed: `ssh_file_stat` called the user's
own home directory and `/tmp` "not found". A model has no way to know the two sets of tools
use different paths, so it got confident wrong answers, and could write somewhere other than
where it believed.

**Since 1.6.0 (stopgap):** at connect the server sees that SFTP can't reach the shell's home
directory and switches SFTP off for the host (`capabilities.sftp: false`). OpenWrt, which
has no SFTP at all, is handled the same way. Every SFTP tool then says "use `ssh_cmd_run`
instead". That removed the wrong answers, but also removed what used to work:
- Text files still work through `ssh_cmd_run` (`cat`, `printf > file`).
- **Binary files can't be copied between the local machine and these hosts through the MCP
  at all**: `ssh_file_transfer` and `ssh_dir_transfer` are off, and `ssh_cmd_run` can't carry
  binary data.

## How other tools handle this (research, 2026-09-29)

- **It's a known Synology behavior.** rclone's SFTP docs say: *"On some SFTP servers (e.g.
  Synology) the paths are different for SSH and SFTP."* DSM's SFTP is chrooted and serves
  shared folders as `/shared_folder`, while the shell and SCP see `/volume1/shared_folder`.
- **rclone: a manual path override.** `--sftp-path-override` lets the *user* supply the
  shell-side path, e.g. `--sftp-path-override /volume1/homes/USER/directory`. rclone doesn't
  discover the mapping itself.
- **Ansible: bypass SFTP.** Its default transfer method, `smart`, tries SFTP, then SCP, then
  `piped`. `piped` streams the file through the SSH exec channel with `dd` on the remote
  (`dd of=<file>` to push, `dd if=<file>` to pull). The pull request that added it (#18643,
  merged 2017) names exactly our two cases: *"cases where neither sftp or scp are
  functional, or where you're pulling dirty tricks that make paths not line up between the
  ssh commands and the file transfer commands."*
- **Automatic path mapping** (this issue's first proposal): no widely used tool found that
  works out Synology's mapping by itself. It would have no precedent, and it would be fragile
  with several volumes, renamed shares and other jailed-SFTP setups.

## Plan: a shell-channel file backend, used when SFTP isn't usable

When `capabilities.sftp` is `false` (no SFTP, or SFTP that can't see the shell's paths), the
file tools move file contents through the SSH exec channel, the way Ansible's `piped` method
does. The exec channel carries arbitrary bytes, so there's no base64 and no size inflation.
All paths are the **real shell paths**: what `ssh_cmd_run` shows is what the file tools use.

| Operation | Through the shell |
|---|---|
| Write / upload | `cat > <file>` (or `dd of=<file>`), content sent on stdin; write to a temp name next to the target, then `mv`, so a broken transfer never leaves a half-written file |
| Read / download | `cat <file>` (or `dd if=<file>`), bytes read from stdout |
| Stat / exists | `ls -ld` / `test -e` (with the same "not found" vs "couldn't check" distinction as today: `exists: false` only for a real "not found") |
| List a directory | `ls -la` (only where `ssh_dir_list_files_basic` needs it) |
| Line edits | Nothing new: they're built on read + write |
| Directory transfer | `tar -cf - <dir>` / `tar -xf -` over the same pipe (BusyBox `tar` supports both) |
| Sudo | `sudo sh -c 'cat > <file>'` / `sudo cat <file>`, with the existing password handling |

Implementation notes:
- **One seam:** everything already goes through `SshClient.open_sftp()`. Put a small
  "file backend" interface behind it (`read_bytes`, `write_bytes`, `stat`, `listdir`,
  `get`/`put`), with the SFTP implementation and the new shell one, so call sites don't grow
  `if sftp else` branches.
- **Report it:** keep `capabilities.sftp: false`, and add something like
  `file_transfer: "shell"` with a plain-English note in `capability_warnings`. For example:
  "SFTP isn't usable here; file tools move data through the shell - same paths as
  ssh_cmd_run".
- **Integrity:** compare the byte count after a transfer (`wc -c`). Add a checksum
  (`sha256sum` / `sha256` / `md5sum`, whichever exists) when available.
- **Progress:** stream in chunks and feed the existing progress reporting, as the SFTP
  transfers do.
- **Windows is out of scope:** Windows targets keep SFTP, which works there.
- **Escape hatch (optional, later):** a per-host `sftp: auto | force | off` setting, the
  rclone-style choice for anyone who deliberately wants Synology's share-based SFTP paths.

## Testing

- **Unit (offline):** the backend chooses shell mode when `capabilities.sftp` is `false`;
  commands are quoted correctly for paths with spaces and quotes; temp-then-`mv` on write;
  "not found" vs "couldn't check" on stat.
- **Live on OpenWrt** (no SFTP):
  - read, write and stat on real paths;
  - `ssh_file_transfer` upload and download of a binary file, compared by checksum with
    `ssh_cmd_run`;
  - line edits;
  - `ssh_dir_transfer`.
- **Live on the Synology NAS** (read-only, plus the scratch folder in claude's home only):
  - the same checks, including a binary round trip;
  - clean up and verify nothing is left.
- **`testing_limited/`:** today these hosts accept "refused clearly" for SFTP-based tools.
  Tighten that to "must give the right answer", and add a binary round-trip test for every
  host.
- **Regression checks:** Linux, macOS, FreeBSD, Alpine and Windows keep using SFTP unchanged.
  Full main suites plus the limited suite, and the cross-platform matrix for the
  client-side parts.

## Sources

- [rclone SFTP documentation (Synology, `--sftp-path-override`)](https://rclone.org/sftp/)
- [Ansible PR #18643: "piped" dd-based transfer method](https://github.com/ansible/ansible/pull/18643)
- [Ansible SSH connection options: sftp / scp / piped / smart](https://oneuptime.com/blog/post/2026-02-21-how-to-use-ansible-ssh-connection-plugin-options/view)
- [Josh Dick: SSH and SCP/SFTP on Synology DSM (SFTP vs SCP paths)](https://joshdick.net/2014/04/12/configuring_ssh_and_scp_sftp_on_dsm_5.0_for_synology_diskstations.html)
- [Synology Community: chroot SFTP and SCP](https://community.synology.com/enu/forum/17/post/9528)

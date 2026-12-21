# Files, edits, and transfers

## Contents

- Reading
- Editing existing files (the line tools)
- Writing whole files
- Copy, move, delete
- Searching and listing
- Transfers between the local machine and the host
- Archives

## Reading

`ssh_file_read(file_path, encoding="utf-8", max_size=10MB)` reads raw bytes
over SFTP and decodes them locally. Prefer it over `cat` / `type` /
`Get-Content`: no shell quoting, and correct Unicode on every platform
(Windows console output corrupts non-ASCII text; SFTP doesn't).

For a slice of a huge log, use the shell instead of reading 10 MB:
`ssh_cmd_run("tail -n 200 /var/log/syslog")` or
`grep -n 'ERROR' file | tail -50`.

If the file needs root to read, use `ssh_cmd_run("cat /path", use_sudo=True)`
or the line tools with `use_sudo=True` (they read with sudo when needed).

## Editing existing files (the line tools)

All four take `match_line`: **literal text** (not a regex), compared against
each line after trimming whitespace, and it must match **exactly one** line.
Zero or several matches -> the tool refuses and tells you, it never guesses.

| Tool | Does |
|---|---|
| `ssh_file_replace_line(file_path, match_line, new_line)` | Swap one line for one line |
| `ssh_file_replace_line_multi(file_path, match_line, new_lines=[...])` | Swap one line for several, or delete it with `[]` |
| `ssh_file_insert_lines_after_match(file_path, match_line, lines_to_insert=[...])` | Insert after a line |
| `ssh_file_delete_line_by_content(file_path, match_line)` | Delete one line |

Helpers for finding the right `match_line`:

- `ssh_file_find_lines_with_pattern(file_path, pattern, regex=False)` - returns
  matching lines with line numbers. Use it first when you're not sure the text
  is unique.
- `ssh_file_get_context_around_line(file_path, match_line, context=5)` - shows
  surrounding lines so you edit the right block.

If a line isn't unique (e.g. `listen 80;` appears in two server blocks), pick a
longer, unique line nearby and use `insert_lines_after_match`, or rewrite the
block with `ssh_file_write` after reading the whole file.

**Safe config edit workflow:**

1. `ssh_file_copy(source_path=f, destination_path=f, append_timestamp=True, use_sudo=True)` - backup.
2. `ssh_file_find_lines_with_pattern` -> `ssh_file_get_context_around_line`.
3. Edit with a line tool (`use_sudo=True` for system files).
4. Validate: `nginx -t`, `apachectl configtest`, `sshd -t`, `visudo -cf FILE`,
   `named-checkconf`, `haproxy -c -f FILE`, `promtool check config FILE`, or
   `python -c 'import yaml,sys; yaml.safe_load(open(sys.argv[1]))' FILE`.
5. Only if validation passes: reload/restart the service and check it is
   active. If it fails: restore the backup with `ssh_file_copy` or
   `ssh_file_move`.

Editing `sshd_config` or firewall rules can lock you out. Validate first, keep
the current session open, and prefer `reload` over `restart`.

## Writing whole files

`ssh_file_write(file_path, content, append=False, use_sudo=False, mode=None, create_dirs=False)`

- Creates or overwrites. `append=True` appends (creates if missing).
- Multi-line content and special characters are handled - no heredoc or
  escaping needed.
- `mode=0o644` / `0o600` / `0o755` sets permissions after writing (ignored on
  Windows).
- `use_sudo=True` writes files only root can write (e.g. `/etc/...`).
- Failures come back as `{success: false, error}`, not an exception - check
  `success`.

Rewriting an existing file loses anything you didn't include. For a one-line
change, the line tools are safer. For a full rewrite, read the file first and
back it up.

## Copy, move, delete

- `ssh_file_copy(source_path, destination_path, append_timestamp=False, use_sudo=False)` - remote->remote file copy.
- `ssh_dir_copy(source_path, destination_path, overwrite, preserve_symlinks, preserve_permissions, use_sudo)` - remote->remote directory copy.
- `ssh_file_move(source, destination, overwrite=False, use_sudo=False)` - move/rename a file **or** directory.
- `ssh_dir_mkdir(path, use_sudo, mode)`.
- `ssh_dir_remove(path, recursive=False)` - immediate, no preview; errors on a non-empty dir unless `recursive=True`.
- `ssh_dir_delete(path, dry_run=True)` - recursive delete, **preview by default**; refuses critical paths (`/`, home, `C:\Windows`, ...) regardless.
- `ssh_dir_batch_delete_files(path, pattern="*.tmp", dry_run=True)` - delete files by glob, **preview by default**.

Always run the dry run, show the user what would go, then repeat with
`dry_run=False`.

**Deleting by age** ("logs older than 30 days"): `ssh_dir_batch_delete_files`
matches by name only, so this goes through the shell. Keep the same two steps:

1. `ssh_cmd_run("find /var/log/app -type f -name '*.log' -mtime +30 -print")`
   and show the user the list (or the count and a sample). **End your turn here**
   and wait for their answer.
2. After they agree, the same command with `-delete` in place of `-print`.

On Windows: `powershell -NoProfile -Command "Get-ChildItem ... | Where-Object
LastWriteTime -lt (Get-Date).AddDays(-30)"` first, then add `| Remove-Item`.

## Searching and listing

| Need | Tool |
|---|---|
| Names in one directory | `ssh_dir_list_files_basic(path)` (SFTP, not recursive) |
| Recursive listing with size/perm/owner/mtime | `ssh_dir_list_advanced(path, max_depth)` |
| Find files by name glob | `ssh_dir_search_glob(path, pattern="*.conf", max_depth, include_dirs)` |
| Find which files contain text | `ssh_dir_search_files_content(dir_path, pattern, regex, case_sensitive)` |
| Find lines in one known file | `ssh_file_find_lines_with_pattern` |
| Size of a directory | `ssh_dir_calc_size(path)` |
| Exists? size? type? mtime? | `ssh_file_stat(path)` |

Keep searches scoped (`/etc/nginx`, not `/`). A search over a big tree may
return `in_progress`; poll it with `ssh_cmd_check_status`.

## Transfers between the local machine and the host

"Local" means the machine running the MCP server, which is usually the user's
computer.

- `ssh_file_transfer(direction="upload"|"download", local_path, remote_path, use_sudo)` - one file over SFTP. Both paths are file paths, not directories.
  - Uploading a script or config file from a Windows machine to Linux/macOS: add
    `line_endings="lf"` (server 1.7.2+). Without it a CRLF file arrives as it is
    and the result has a `warning`; a script then fails with "bad interpreter" or
    `\r: command not found`. Binary files are never converted.
- `ssh_dir_transfer(direction, local_path, remote_path, use_sudo)` - a folder, sent as one archive (tar.gz, or zip for Windows hosts).
  - upload: the **contents** of `local_path` land directly in `remote_path`.
  - download: the remote folder itself lands **inside** `local_path`
    (`/srv/proj` -> `local_path/proj`).
  - Check `files_location` in the result.
  - It does not convert line endings. If the result has a `warning` about CRLF
    text files, fix those files on the host or upload them singly with
    `line_endings="lf"`.

Large transfers return `in_progress` with a `handle_id`; poll with
`ssh_cmd_check_status` for `progress.percent`.

On hosts without SFTP, transfers are unavailable. Small text files can go
through `ssh_cmd_run` (`printf '%s' '...' > file` / `cat file`). Tell the user
about anything larger.

## Archives

- `ssh_archive_create(source_path, archive_path, format, use_sudo)` - tar.gz on
  Linux/macOS, zip on Windows (a `.tar.gz` request on Windows is corrected to
  `.zip`).
- `ssh_archive_extract(archive_path, destination_path, overwrite, use_sudo)` -
  format comes from the extension. Linux/macOS accept `.tar.gz`, `.tgz`,
  `.tar`; Windows accepts `.zip`. A single top-level folder is stripped.
- Archives aren't portable across platform families with these tools. To move
  data between a Windows host and a Linux host, download to the local machine
  and upload to the other.

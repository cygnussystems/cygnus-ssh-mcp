<!-- mcp-name: io.github.cygnussystems/cygnus-ssh-mcp -->
<div align="center">

<img src="https://raw.githubusercontent.com/cygnussystems/cygnus-ssh-mcp/master/assets/banner.png" alt="cygnus-ssh-mcp" width="400">

# cygnus-ssh-mcp

**Cross-platform SSH MCP server with 46 purpose-built tools for real server management by AI agents**

[![PyPI version](https://img.shields.io/pypi/v/cygnus-ssh-mcp.svg)](https://pypi.org/project/cygnus-ssh-mcp/)
[![Python](https://img.shields.io/pypi/pyversions/cygnus-ssh-mcp.svg)](https://pypi.org/project/cygnus-ssh-mcp/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Tests](https://github.com/cygnussystems/cygnus-ssh-mcp/actions/workflows/test.yml/badge.svg)](https://github.com/cygnussystems/cygnus-ssh-mcp/actions/workflows/test.yml)

*Lets Claude, OpenCode, or any MCP-compatible AI assistant administer your Linux,
macOS, and Windows servers over SSH, with 46 specialized tools*

[Prerequisites](#prerequisites-ssh-on-your-target-servers) · [Installation](#installation) · [Quick Start](#quick-start) · [Security model](#security-model) · [Features](#features) · [Agent skill](#agent-skill) · [Documentation](https://cygnussystems.github.io/cygnus-ssh-mcp/)

</div>

---

> [!TIP]
> **A note from the author:** I've been running this daily since April 2025 — over a
> year now — to manage a dozen+ machines and devices, plus a Proxmox host running
> 30+ containers, across a network tied together with Tailscale. It started as a
> tool to solve my own problem, and it's saved me a huge amount of manual work ever
> since. After a year of running it against Linux, I've since added support for
> Windows, macOS, and other devices with reduced shells like BusyBox. I'm
> open-sourcing it now because I think anyone running real infrastructure will find
> it just as useful. This is a young *public* repo, but the tool behind it isn't new
> or unproven — it's been battle-tested against my own servers for over a year.
>
> If you find it useful, a ⭐ star or a mention to someone who manages their own
> infrastructure goes a long way for a project this new — thank you!

---

## Why cygnus-ssh-mcp?

**cygnus-ssh-mcp is an MCP server - usable from Claude Desktop, Claude Code,
OpenCode, or any other MCP-compatible client - that connects your AI assistant
directly to your remote servers over SSH, exposing 46 purpose-built tools instead
of one generic command-runner.** It turns natural-language requests into real
systems administration - connecting by alias, editing files, managing background
processes, handling sudo - across Linux, macOS, and Windows targets alike.

Doing that properly means solving a pile of genuinely hard, per-platform problems
that a naive `ssh` wrapper never has to face - and that this project hit and fixed
the hard way, including:

- Getting a *real* PID back from a Windows target, instead of a meaningless local channel number
- Recovering the actual exit code when Win32-OpenSSH silently flattens it to `1`
- Reading file contents via SFTP instead of `Get-Content`, because PowerShell's console encodes stdout in its OEM code page and corrupts anything non-ASCII
- Killing a `sudo`'d background process without leaving its privileged child orphaned or blindly firing SIGKILL at the wrong PID

None of this shows up until you actually run these tools against real Linux, macOS,
and Windows targets under real conditions - which is exactly how every one of these
was found and fixed here, not guessed at from documentation.

| What you get | Basic SSH MCP | cygnus-ssh-mcp |
|--------------|:-------------:|:--------------:|
| Run commands | ✅ | ✅ |
| Pre-configured hosts with aliases | ❌ | ✅ |
| Sudo support (Linux/macOS) | Limited | ✅ |
| Windows Server support | ❌ | ✅ |
| Background task management | ❌ | ✅ |
| Line-level file editing | ❌ | ✅ |
| Command history with output | ❌ | ✅ |
| Recursive directory operations | ❌ | ✅ |
| Archive create/extract | ❌ | ✅ |
| Full Unicode support | Varies | ✅ |

Beyond Linux, macOS, and Windows, cygnus-ssh-mcp can also reach further -
routers, NAS boxes, and other non-standard SSH targets connect too, via a
`flex` platform type and a capability probe that detects what each device's
shell can actually do. See [Connecting to Alternate Platforms](#connecting-to-alternate-platforms) below.

> [!WARNING]
> **Alternate-platform (`flex`) support is a work in progress.** It's been
> verified against several real devices, but the space of routers/NAS/embedded
> systems is huge - expect rough edges on hardware that hasn't been tried yet.

### Example agent tasks

Ask your MCP-capable agent to:

- "Check disk space, memory, uptime, and recent logs on my `web` host."
- "Patch this remote config file safely and show me the diff."
- "Upload this build artifact, extract it, and restart the service."
- "Start this command in the background and fetch the output later."
- "Inspect running processes on my Windows SSH host."

---

## Platform Support

cygnus-ssh-mcp works from **any client** (Windows, Linux, macOS) to **any target server**:

<div align="center">
<img src="https://raw.githubusercontent.com/cygnussystems/cygnus-ssh-mcp/master/assets/ssh_mcp_platforms.png" alt="Platform Support" width="600">
</div>

| From (Client) | To (Target) | Status |
|---------------|-------------|--------|
| Windows | Linux | ✅ Tested |
| Windows | Windows | ✅ Tested |
| Linux | Linux | ✅ Tested |
| Linux | Windows | ✅ Tested |
| macOS | Any | ✅ Supported |

**Windows targets** require OpenSSH Server installed and running.

---

## Prerequisites: SSH on Your Target Servers

cygnus-ssh-mcp connects over standard SSH - it doesn't provide SSH itself, so each
server you want to manage needs an SSH server already installed and running.

**Linux** - usually pre-installed on server distros; if not:
```bash
sudo apt install openssh-server   # Debian/Ubuntu
sudo systemctl enable --now ssh
```

**macOS** - enable Remote Login in System Preferences → Sharing, or from the terminal:
```bash
sudo systemsetup -setremotelogin on
```

**Windows** (Server 2019+, or Windows 10/11) - OpenSSH Server is an optional feature:
```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Start-Service sshd
Set-Service -Name sshd -StartupType 'Automatic'
```
See [Windows Support](docs/25-windows-support.md) for Windows Server 2016 and other edge cases.

---

## Installation

Pick **one** of the two options below - they're independent tools that don't share
storage, so commands from one won't see or affect what the other did.

### Option A: pip (a persistent install)

```bash
pip install cygnus-ssh-mcp
```

> **Intel Mac and `Failed to build bcrypt`?** pip is trying to compile the newest
> `bcrypt` from source, which needs a Rust toolchain. Use
> `pip install --prefer-binary cygnus-ssh-mcp` to take the newest prebuilt version instead.

Uninstalling or upgrading:

```bash
pip uninstall cygnus-ssh-mcp
pip install --upgrade cygnus-ssh-mcp
```

### Option B: uvx (no install at all)

> [!NOTE]
> **What's `uvx`?** It's part of [`uv`](https://docs.astral.sh/uv/) (a fast Python
> package manager) - `uvx <package>` downloads a package into a disposable,
> isolated cache and runs it immediately, without installing it into your system
> Python, a project, or anywhere `pip` can see. Nothing lingers afterward for you
> to manage. It's the easiest option if you just want your MCP client to launch
> this server without thinking about Python environments at all.

```bash
uvx cygnus-ssh-mcp
```

There's nothing to "uninstall" - `uvx` re-resolves and re-fetches the latest
version on every run anyway. To force a fresh fetch or clear its cache instead:

```bash
uvx --refresh cygnus-ssh-mcp   # force this run to ignore the cache
uv cache clean                 # clear uv's entire package cache
```

If you want a `uvx`-style setup that *does* persist (so it doesn't re-fetch every
time) and can be upgraded deliberately, use `uv tool install cygnus-ssh-mcp`
instead - manage that with `uv tool uninstall cygnus-ssh-mcp` / `uv tool upgrade
cygnus-ssh-mcp`. This is still separate from `pip` (Option A) - don't mix `pip`
commands with anything set up via `uv`/`uvx`, they can't see each other.

---

## Quick Start

### 1. Add your hosts

You don't need to create anything by hand - the first time the server starts, it
automatically creates an empty host config file at `~/.mcp_ssh_hosts.toml` (secure
`0o600` permissions) if nothing is there yet. Just open that file (or use
`ssh_conn_add_host` from within your AI assistant) and add entries like:

```toml
# Minimal (password auth) - only required fields
["user@server.example.com"]
password = "your_password"
port = 22

# With alias and sudo (most common setup)
["admin@production.example.com"]
password = "your_password"
port = 22
sudo_password = "sudo_pass"        # optional: for use_sudo operations
alias = "prod"                     # optional: connect by alias
description = "Production server"  # optional: for documentation

# SSH key authentication
["deploy@staging.example.com"]
keyfile = "~/.ssh/id_ed25519"
port = 22
alias = "staging"

# Windows Server (requires OpenSSH)
["administrator@winserver.example.com"]
password = "your_password"
port = 22
alias = "win-prod"
```

**Required:** `password` or `keyfile`. The section name must be quoted: `["user@host"]`.
**Optional:** `port` (default 22), `alias`, `description`, `sudo_password`,
`key_passphrase`, `host_key_policy`, `host_key_fingerprint`

`sudo_password` is optional if your account uses password auth - when omitted, the
regular `password` is reused for `use_sudo` operations too. It's only required if
your sudo password differs from your login password, or if you're using SSH key
auth (`keyfile`) with no `password` field at all - in that case, either set
`sudo_password` explicitly or configure passwordless sudo on the server.

> [!TIP]
> **Host file locations:** Default is `~/.mcp_ssh_hosts.toml`. Falls back to `./mcp_ssh_hosts.toml` if not found.
> Use `--config /path/to/hosts.toml` for a custom location. If a file already exists
> at whichever path is used, it is **never** overwritten or reset - auto-creation
> only ever happens when nothing is there yet.

> [!WARNING]
> **Watch for hidden file extensions.** If you create this file yourself in Notepad
> or TextEdit, Windows and macOS both hide known extensions by default - a file you
> named `mcp_ssh_hosts.toml` can silently actually be saved as
> `mcp_ssh_hosts.toml.txt`, and the server will never find it. Turn on "show file
> extensions" in Explorer/Finder, or verify from a terminal:
> `ls -la ~/.mcp_ssh_hosts.toml*` (macOS/Linux) or
> `dir %USERPROFILE%\.mcp_ssh_hosts.toml*` (Windows) - either should show exactly
> one file, with no extra extension after `.toml`.

### 2. Add to your MCP client

Most MCP clients (Claude Desktop, Claude Code, OpenCode, Cursor, Cline, Windsurf,
and others) use the same `mcpServers` JSON shape shown below - only the config
file's name and location differ per client. Claude Desktop is used as the concrete
example here; see the Claude Code note further down for one client that differs,
or check your own client's docs for its config file's path.

> [!WARNING]
> **Python must be on `PATH` for `"command": "cygnus-ssh-mcp"` (below) to work at
> all.** This is the most common reason an MCP client fails to start the server
> (or the tool list never appears) - and with Python often installed in several
> different places on one machine, it's easy to hit. Check first with:
> ```bash
> python --version   # Windows/macOS/Linux
> python3 --version  # macOS/Linux, if the above isn't found
> ```
> If that fails with "not recognized"/"command not found", Python isn't on `PATH` -
> fix that first (reinstall Python with "Add to PATH" checked on Windows, or add it
> to your shell profile), or work around it entirely by finding the full path to
> the installed executable instead: `where cygnus-ssh-mcp` (Windows) or
> `which cygnus-ssh-mcp` (macOS/Linux), then use that directly as `command`:
> ```json
> {
>   "mcpServers": {
>     "ssh": {
>       "command": "C:\\Users\\yourname\\AppData\\Local\\Programs\\Python\\Python312\\Scripts\\cygnus-ssh-mcp.exe",
>       "args": ["--config", "C:\\Users\\yourname\\.mcp_ssh_hosts.toml"]
>     }
>   }
> }
> ```

For Claude Desktop, edit `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "ssh": {
      "command": "cygnus-ssh-mcp"
    }
  }
}
```

Or with a custom hosts file location:

```json
{
  "mcpServers": {
    "ssh": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "/path/to/my_hosts.toml"]
    }
  }
}
```

On Windows, use an absolute path with **escaped** backslashes (JSON needs `\\`, not
a single `\`):

```json
{
  "mcpServers": {
    "ssh": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "C:\\Users\\yourname\\.mcp_ssh_hosts.toml"]
    }
  }
}
```

**Using [Claude Code](https://claude.com/claude-code) instead of Claude Desktop?**
It reads its own project-level `.mcp.json` file (in your project root) rather than
`claude_desktop_config.json`, and its schema supports a couple of extra fields
Desktop doesn't have:

```json
{
  "mcpServers": {
    "cygnus_ssh": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "/path/to/.mcp_ssh_hosts.toml"],
      "working_dir": "/path/to/your/project",
      "auto_start": true
    }
  }
}
```

- **`working_dir`** - the directory the server process runs from. Claude Desktop
  has no equivalent - it doesn't expose a configurable working directory at all,
  which is exactly why the Desktop examples above always use absolute paths.
- **`auto_start`** - whether Claude Code starts this server automatically. Claude
  Desktop always auto-starts every configured server; there's no toggle for it.

Everything else - the `--config` argument, and the PATH/backslash caveats from the
warning above - applies the same way to both clients.

### 3. Start managing servers

> [!NOTE]
> `PROD` in the examples below is just an example **alias** (`alias = "prod"` in the
> hosts file from step 1) - it's not a magic name. If a host doesn't have an alias
> configured, refer to it by its full `user@host` key instead, e.g. "Connect to
> admin@203.0.113.10 and..." or "Connect to deploy@myserver.example.com and...".
>
> Depending on which LLM/client you're using, it may not automatically realize it
> should reach for this MCP server - if it tries to answer without connecting, or
> claims it can't access remote servers, explicitly tell it to use the SSH MCP
> tools (e.g. "use the ssh MCP to connect to PROD and...").

Just say:

> "Connect to PROD and tell me about the machine - hardware, status, everything"

> "Connect to the GPU box and tell me how many graphics cards it has and how much
> total VRAM"

> "Edit /etc/nginx/nginx.conf and change worker_connections to 2048"

> "Find all .log files larger than 100MB in /var/log"

> "Connect to WEB1 and WEB2 and tell me where their nginx configuration differs"

It handles multi-step jobs just as easily - install packages, edit configs, open
firewall ports, and restart services, all in one request:

> "Install PostgreSQL, set it to listen on all interfaces, add a pg_hba.conf rule
> for remote connections, open port 5432 in the firewall, and create a database
> called analytics"

> "Set up a full LAMP stack, download the latest WordPress, configure
> wp-config.php with a new database, and get the site running at
> /var/www/wordpress"

> "Get a Let's Encrypt certificate for example.com, configure nginx to serve it
> over HTTPS, and redirect all HTTP traffic to it"

> "My Node app in /opt/api keeps crashing - check the logs, find out why, and set
> it up as a systemd service that restarts automatically"

> "Audit PROD's security - check what ports are open, what's actually listening on
> them, whether the firewall rules match, and flag anything that looks like it
> shouldn't be exposed to the internet"

---

## Connecting to Alternate Platforms

> [!WARNING]
> **This is a work in progress.** It's been verified against several real
> devices below, but routers/NAS/embedded systems vary enormously - expect to
> hit devices that don't work yet, and please open an issue if you do.

Beyond Linux, macOS, and Windows, cygnus-ssh-mcp connects to **any SSH target
that responds to a basic shell command** - routers, NAS boxes, BSD-kernel
appliances, and other embedded Linux devices. These report `os_type: "flex"`.

On connect, a one-time capability probe checks the specific shell/coreutils
features this project's tools depend on (GNU `find -printf`, `stat -c`, `du
-sb`, `tar --strip-components`, `ps -o pgid=`, `xargs -0`, and more) - many
embedded/BusyBox-based devices only support a smaller flag set than full GNU
coreutils. The results come back from `ssh_conn_connect` as `capabilities`
and, for anything missing, `capability_warnings`. A tool that needs a missing
capability fails with a clear error naming exactly what's unavailable and,
where one exists, a concrete fallback - nothing silently degrades. Where a
portable alternative exists (e.g. glob search and directory size without GNU
`find -printf`), the tool simply uses it.

The probe also checks that **SFTP is usable**: some devices have no SFTP at all
(OpenWrt), and some offer an SFTP that shows a different filesystem than the
shell (Synology DSM's share-only SFTP). Either way, SFTP-based file tools then
say so and point to `ssh_cmd_run`, instead of giving wrong answers.

**Verified against** (each by an automated suite that walks an everyday
administration workflow and checks every tool's answer against the shell):

| Device | Result |
|---|---|
| Alpine Linux (BusyBox) | Connects as `linux`; no `bash`/`sudo`/GNU `find -printf`/`ps -o pgid=` - gated tools fail with clear fallback messages, everything else works |
| OpenWrt | Connects as `linux`; root-only, no SFTP, most GNU extensions absent - shell-based tools work, file work goes through `ssh_cmd_run` |
| FreeBSD | Connects as `flex`; no `bash` by default, sudo/task tooling adapted to use `sh` |
| Synology DSM (NAS) | Connects as `linux`; full GNU coreutils and `sudo`, but its SFTP only shows shared folders, so SFTP-based file tools are disabled and file work goes through `ssh_cmd_run` |

**Known limitation:** some devices reject SSH shell access entirely for an
account, even one with admin-level permissions - this shows up as every
command (even a bare `echo`) failing immediately after a successful login. No
capability probe can fix that; `ssh_conn_connect` explains the situation
in that failure rather than a generic error.

Full details, capability list, and current gaps:
[docs/26-alternate-platforms.md](docs/26-alternate-platforms.md).

---

## Security model

This server gives an AI agent a shell - and, where sudo works, root - on every host
you configure. Read [SECURITY.md](SECURITY.md) for the full threat model; in short:

- **Several connections, each opened explicitly.** Since 2.0.0 several hosts can be
  connected at the same time (at most 8). A connection is only opened by an explicit
  `ssh_conn_connect`; nothing connects on its own. Every call that acts on a remote
  machine names its host, and its result says where it ran (`ran_on`), so a command
  can't land on whichever host happens to be connected.

- **Least privilege on the hosts.** Connect as a dedicated non-root user with scoped
  sudo (or none), using a dedicated SSH key rather than your personal one. Configure
  only the hosts the agent needs.
- **Tool output is untrusted.** Files, logs and command output can carry prompt
  injection. Keep your MCP client's approval prompts on for commands and anything
  destructive; every tool carries MCP annotations (`readOnlyHint`,
  `destructiveHint`) so clients can tell reading from changing.
- **Host keys are verified** (1.7.0+): trust on first connect, then a changed key is
  refused. `strict` mode and per-host key pinning are available - see
  [Host Key Verification](docs/30-host-configuration.md#host-key-verification).
- **Secrets are plaintext in the hosts file** (`0600`). The host tools never return a
  stored secret, but passwords passed to `ssh_conn_add_host`/`ssh_host_update` go
  through the model - prefer keys, and prefer editing the file yourself. Without a
  `sudo_password`, the login password is reused for sudo.
- **Local file access.** The transfer tools read and write local paths with your
  permissions; archive extraction refuses entries that escape the destination.

### Environment variables

| Variable | Effect |
|----------|--------|
| `MCP_SSH_MAX_WAIT` | Max seconds one `ssh_cmd_run` call blocks before handing off (default 50; `0` = no cap). Same as `--max-wait`. |
| `MCP_SSH_MAX_OUTPUT` / `MCP_SSH_INLINE_OUTPUT` / `MCP_SSH_OUTPUT_MEMORY` | Output memory limits. Same as `--max-output` / `--inline-output` / `--output-memory`. |
| `MCP_SSH_TOOLS` | Which tools are offered: `all` (default) or a comma-separated list of groups. Same as `--tools`; see [Tool groups](#tool-groups). |
| `MCP_SSH_HOST_KEY_POLICY` | Default host-key policy: `accept-new` (default), `strict`, or `off` (unsafe). |
| `MCP_SSH_KNOWN_HOSTS` | The server's own known-hosts file (default `~/.mcp_ssh_known_hosts`). |

### Tool groups

All 46 tools are offered by default. A client that loads every tool description up
front can be given fewer (2.0.0+): `--tools` (or `MCP_SSH_TOOLS`) takes `all` or a
comma-separated list of groups. `core` is always on.

| Group | Tools | What is in it |
|-------|-------|---------------|
| `core` (always on) | 20 | Connecting, host settings, `ssh_cmd_run` and following a command (`ssh_cmd_check_status`, `ssh_cmd_output`, `ssh_cmd_kill`), background tasks, `ssh_file_transfer`, `list_tools` |
| `history` | 2 | `ssh_cmd_history`, `ssh_cmd_clear_history` |
| `files` | 11 | Reading, writing and line editing of files: every `ssh_file_*` tool except `ssh_file_transfer` |
| `dirs` | 11 | Every `ssh_dir_*` tool, including `ssh_dir_transfer` |
| `archives` | 2 | `ssh_archive_create`, `ssh_archive_extract` |

```json
{
  "mcpServers": {
    "ssh": {
      "command": "cygnus-ssh-mcp",
      "args": ["--tools", "core,files"]
    }
  }
}
```

This offers 31 tools: `core` and `files`. A tool that is left out does not exist for
the client. An unknown group name stops the server at startup.

---

## Features

### Host Configuration

Stop typing credentials. Connect by alias.

```toml
["admin@server.com"]
password = "secret"
port = 22
alias = "web"
```

Then just: *"Connect to WEB"*

Supports **password**, **SSH key**, and **encrypted keys with passphrase**.

Update a field on an existing host without losing the rest (`ssh_host_update`), or
switch every host tool to an alternate config file for the session
(`ssh_host_use_config`) - handy for keeping separate host lists per project or
environment.

---

### Several Hosts at Once

Connect each host once; the connections stay open side by side (at most 8). Every
call names the host it is for, and every result says where it ran.

```python
ssh_conn_connect(host="web1")
ssh_conn_connect(host="web2")             # web1 stays open

ssh_cmd_run(host="web1", command="nginx -v")
ssh_cmd_run(host="web2", command="nginx -v")   # result has "ran_on": "web2"

ssh_conn_status()                         # lists the open connections
ssh_host_disconnect(host="web2")          # close one; without host: close all
```

There is no "current" host. A call without `host`, to an unknown host, or to a host
that isn't connected fails and runs nothing. A long transfer on one host does not
block a command on another. See
[Working with Several Hosts](docs/35-multiple-hosts.md), and
[Upgrading from 1.x to 2.0](docs/90-upgrading.md) if you used an earlier version.

---

### Line-Level File Editing

Edit config files with surgical precision—no download/upload needed.

```python
# Replace a single line
ssh_file_replace_line(
    host="web",
    file_path="/etc/nginx/nginx.conf",
    match_line="worker_connections 1024;",
    new_line="worker_connections 4096;"
)

# Insert lines after a match
ssh_file_insert_lines_after_match(
    host="web",
    file_path="/etc/hosts",
    match_line="# Custom entries",
    lines_to_insert=["192.168.1.10 app.local", "192.168.1.11 db.local"]
)
```

**Safety built-in**: Operations fail if the match isn't unique—no accidental mass edits.

---

### Background Task Management

Launch long-running processes and check back later.

```python
# Start a backup (returns immediately)
ssh_task_launch(host="web", command="./backup.sh", stdout_log="/var/log/backup.log")

# Check status anytime
ssh_task_status(host="web", pid=12345)  # → 'running' or 'exited'

# Kill if needed
ssh_task_kill(host="web", pid=12345, force=True)
```

---

### Comprehensive Sudo Support

The file, directory, archive, command and task tools take `use_sudo`. Passwordless sudo is tried first; otherwise the configured password is sent to `sudo` over the SSH channel's input - never on the command line, so it doesn't show up in the host's process list or in the server's log.

```python
ssh_file_write(host="web", file_path="/etc/app/config.yaml", content="...", use_sudo=True)
ssh_dir_mkdir(host="web", path="/opt/myapp", use_sudo=True)
ssh_archive_extract(host="web", archive_path="/backup.tar.gz", destination_path="/", use_sudo=True)
```

---

### Three-Way Timeout System

Never get stuck on a hanging command - and never lose track of a long one either.

```python
ssh_cmd_run(
    host="web",
    command="./long_script.sh",
    io_timeout=60.0,        # Check back in if silent for 60s (does NOT kill it)
    wait_timeout=20.0,      # Or check back in every 20s regardless of activity
    runtime_timeout=3600.0  # Hard safety cap - the only one that actually kills it
)
```

`io_timeout` and `wait_timeout` never kill the remote command - they hand off to
background monitoring so you can check back later (`ssh_cmd_check_status`), read
output collected so far (`ssh_cmd_output`), or decide to end it early
(`ssh_cmd_kill`). Only `runtime_timeout` ever terminates anything.

A single call never blocks longer than **50 seconds** (`--max-wait` /
`MCP_SSH_MAX_WAIT`), because many MCP clients (e.g. OpenCode) abort a tool call at 60s and
the handoff would be lost. Longer commands just return a normal `wait_timeout` handoff with
`wait_capped: true` - poll them, or use `ssh_task_launch` for anything that runs for minutes.

---

### Full Unicode Support

Write and read files with emojis, international text, and special characters—on **all platforms**.

```
✅ ❌ 🎉 • → ≥ ∞ │ ┌ ─ 你好 مرحبا Привет café naïve
```

**How it works:** `ssh_file_read` and `ssh_file_write` use SFTP for direct binary transfer, completely bypassing shell encoding issues. This means Unicode works perfectly even on Windows targets where PowerShell's console encoding would normally corrupt special characters. The server's own PowerShell scripts write UTF-8 too, so file names in Windows results (delete previews, glob search, listings) keep their exact spelling. Line edits keep a file's own line endings (CRLF stays CRLF).

---

### Windows Server Support

Full support for Windows targets with OpenSSH Server:

- **PowerShell & CMD** command execution
- **Windows path handling** (backslashes, drive letters, UNC paths)
- **Administrator detection** — shows if session has elevated privileges
- **SFTP-based file operations** — Unicode-safe, no encoding issues

Note: `use_sudo` is ignored on Windows (no sudo equivalent). For elevated operations, connect with an Administrator account.

---

### And Much More...

- **Command history** with output retention and pattern filtering, across all connected hosts
- **Recursive directory operations**: search, copy, delete with dry-run
- **Archive operations**: create and extract tar.gz
- **System info**: OS version, memory, disk, CPU, uptime
- **Pattern search**: regex and plain text in files
- **Alternate host config files**: switch host lists per project/environment without restarting
- **Tool groups**: offer a client only the groups of tools it needs (`--tools core,files`)

---

## All 46 Tools

Every tool that acts on a remote machine takes a required `host` (the alias or
`user@host` key of a connected host). The [Tools Reference](docs/40-tools-reference.md)
has every parameter.

### Connection & Host Management (12 tools)

| Tool | Description |
|------|-------------|
| `ssh_conn_connect` | Connect to a pre-configured host (by key or alias); other connections stay open |
| `ssh_conn_is_connected` | Check that the connection to a host works |
| `ssh_conn_status` | List the open connections, or one connection's status (user, host, OS, cwd) |
| `ssh_conn_host_info` | Get detailed system information |
| `ssh_conn_verify_sudo` | Verify sudo access |
| `ssh_conn_add_host` | Add new host to configuration |
| `ssh_host_list` | List all configured hosts |
| `ssh_host_update` | Update fields on an existing host (rotate password, change port, etc.) in place |
| `ssh_host_remove` | Remove host from configuration |
| `ssh_host_use_config` | Switch to an alternate host config file for the session |
| `ssh_host_disconnect` | Disconnect one host, or all |
| `list_tools` | List all available tools |

### Command Execution (6 tools)

| Tool | Description |
|------|-------------|
| `ssh_cmd_run` | Execute command with I/O, wait, and runtime timeouts |
| `ssh_cmd_kill` | Terminate running command |
| `ssh_cmd_check_status` | Check command status |
| `ssh_cmd_output` | Retrieve output from command |
| `ssh_cmd_history` | Get command history with filtering, for one host or all |
| `ssh_cmd_clear_history` | Clear command history, for one host or all |

### Background Tasks (3 tools)

| Tool | Description |
|------|-------------|
| `ssh_task_launch` | Launch command in background |
| `ssh_task_status` | Check if task is running |
| `ssh_task_kill` | Send signal to task |

### File Operations (12 tools)

| Tool | Description |
|------|-------------|
| `ssh_file_stat` | Get file metadata |
| `ssh_file_read` | Read file contents via SFTP (Unicode-safe) |
| `ssh_file_write` | Create/overwrite/append file |
| `ssh_file_copy` | Copy file |
| `ssh_file_move` | Move or rename file |
| `ssh_file_transfer` | Upload or download files |
| `ssh_file_find_lines_with_pattern` | Search for pattern in file |
| `ssh_file_get_context_around_line` | Get context around match |
| `ssh_file_replace_line` | Replace single line |
| `ssh_file_replace_line_multi` | Replace with multiple lines |
| `ssh_file_insert_lines_after_match` | Insert lines after match |
| `ssh_file_delete_line_by_content` | Delete line by content |

### Directory Operations (11 tools)

| Tool | Description |
|------|-------------|
| `ssh_dir_mkdir` | Create directory |
| `ssh_dir_remove` | Remove directory |
| `ssh_dir_list_files_basic` | Basic directory listing |
| `ssh_dir_list_advanced` | Recursive listing with metadata |
| `ssh_dir_search_glob` | Search files by pattern |
| `ssh_dir_search_files_content` | Search text in files |
| `ssh_dir_calc_size` | Calculate directory size |
| `ssh_dir_delete` | Delete with dry-run support |
| `ssh_dir_batch_delete_files` | Batch delete by pattern |
| `ssh_dir_copy` | Copy directory recursively |
| `ssh_dir_transfer` | Upload or download whole directories (archive-based) |

### Archive Operations (2 tools)

| Tool | Description |
|------|-------------|
| `ssh_archive_create` | Create tar.gz archive |
| `ssh_archive_extract` | Extract archive |

---

## Agent skill

The MCP server gives an agent the tools; the **cygnus-ssh** Agent Skill teaches it to
use them well: picking `ssh_cmd_run` vs `ssh_task_launch`, polling a timed-out command
instead of running it twice, editing config files safely, handling a changed host key,
and the Windows / macOS / BusyBox / no-SFTP differences.

Download `cygnus-ssh-skill-<version>.zip` from the
[latest release](https://github.com/cygnussystems/cygnus-ssh-mcp/releases/latest)
(or use [`skills/cygnus-ssh/`](skills/cygnus-ssh/) from the source tree), then:

- **Claude Code:** unzip and copy the `cygnus-ssh` folder to `~/.claude/skills/` (all
  projects) or `<project>/.claude/skills/` (one project).
- **Claude Desktop / claude.ai:** upload the zip as it is under Settings ->
  Capabilities -> Skills.
- **Other agents:** put the `cygnus-ssh` folder wherever your agent loads skills from.

---

## Documentation

**Full docs site: [cygnussystems.github.io/cygnus-ssh-mcp](https://cygnussystems.github.io/cygnus-ssh-mcp/)**
— searchable, with navigation. Or browse the raw files directly in [docs/](docs/):

- [Overview](docs/10-overview.md)
- [Installation](docs/15-installation.md)
- [Platform Compatibility](docs/20-platform-compatibility.md)
- [Windows Support](docs/25-windows-support.md)
- [Alternate Platforms (flex)](docs/26-alternate-platforms.md)
- [Host Configuration](docs/30-host-configuration.md)
- [Working with Several Hosts](docs/35-multiple-hosts.md)
- [Tools Reference](docs/40-tools-reference.md)
- [Command Execution](docs/50-command-execution.md)
- [Process Management](docs/60-process-management.md)
- [Logging](docs/70-logging.md)
- [Claude Desktop Setup](docs/80-claude-desktop.md)
- [Upgrading from 1.x to 2.0](docs/90-upgrading.md)

---

## Use Cases

- **DevOps Automation** — Deploy, configure, and manage servers via AI
- **Log Analysis** — Search and analyze logs across multiple servers
- **Configuration Management** — Edit configs with precision line operations
- **Backup & Recovery** — Create archives, transfer files, restore backups
- **System Monitoring** — Check status, verify services, monitor processes
- **Security Auditing** — Search for sensitive patterns, verify configurations

---

## License

[GPL-3.0](LICENSE) — Free and open source.

---

<div align="center">

**Built by [Cygnus Systems](https://github.com/cygnussystems)**

*Star this repo if you find it useful!*

</div>

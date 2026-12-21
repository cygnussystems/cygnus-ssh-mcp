# cygnus-ssh-mcp

## Tagline
SSH control of remote Linux, macOS and Windows servers for AI assistants: 46 purpose-built tools.

## Description
cygnus-ssh-mcp lets an AI assistant administer remote servers over SSH. It runs on your own
machine (stdio) and connects to the hosts you have configured; commands run on those remote
hosts, not on your computer. Only the file-transfer tools read or write local files.

Instead of one generic "run this command" tool it has 46 tools built for the job: commands
that survive long waits (a slow command is handed off and polled, never re-run), background
tasks that outlive the connection, line-level file editing that does not depend on shell
quoting, directory search, archives, and file and directory transfer. Sudo is supported on
Linux and macOS, and the sudo password never appears on a command line.

Several hosts can be connected at the same time. Each connection is opened explicitly, every
call names the host it is for, and every result says where it ran, so a command does not land
on whichever host happens to be connected. Work on one host does not block another.

It verifies SSH host keys (trust on first use, strict mode, or a pinned fingerprint), and
every tool declares whether it only reads or can change things, so a client can ask for
confirmation where it matters. Tested on Debian, macOS and Windows Server, and on limited
systems such as Alpine, FreeBSD, OpenWrt and a Synology NAS.

It is for people who manage servers and want an assistant to do real work on them:
inspecting, troubleshooting, editing configuration, deploying and moving files.

## Setup Requirements
- `MCP_SSH_MAX_WAIT` (optional): Seconds one tool call waits before handing a slow command off for polling. Default 50; 0 removes the cap. https://cygnussystems.github.io/cygnus-ssh-mcp/50-command-execution/
- `MCP_SSH_TOOLS` (optional): Which tools are offered: all (default) or a comma-separated list of groups (core, history, files, dirs, archives; core is always on). https://cygnussystems.github.io/cygnus-ssh-mcp/40-tools-reference/#tool-groups
- `MCP_SSH_HOST_KEY_POLICY` (optional): Default host-key policy: accept-new (default), strict, or off (unsafe). https://cygnussystems.github.io/cygnus-ssh-mcp/30-host-configuration/
- `MCP_SSH_KNOWN_HOSTS` (optional): Path of the server's own known-hosts file. Default ~/.mcp_ssh_known_hosts. https://cygnussystems.github.io/cygnus-ssh-mcp/30-host-configuration/
- `MCP_SSH_MAX_OUTPUT` (optional): Output kept in memory per command and stream, in bytes. Default 2097152. https://cygnussystems.github.io/cygnus-ssh-mcp/50-command-execution/
- `MCP_SSH_INLINE_OUTPUT` (optional): Most recent output returned inline per stream, in bytes. Default 32768. https://cygnussystems.github.io/cygnus-ssh-mcp/50-command-execution/
- `MCP_SSH_OUTPUT_MEMORY` (optional): Total output memory across the command history, in bytes. Default 52428800. https://cygnussystems.github.io/cygnus-ssh-mcp/50-command-execution/

No API key or account is needed. Hosts are added with the `ssh_conn_add_host` tool and stored
in a local file, `~/.mcp_ssh_hosts.toml`, created on first start.

## Category
Cloud & DevOps

## Features
- Works with Linux, macOS and Windows Server targets; also BSD, routers and NAS systems
- Several hosts connected at once; every call names its host and every result says where it ran
- Commands that outlast the client's timeout are handed off and polled, never run twice
- Background tasks that survive a disconnect, with log files and a wait option
- Line-level file editing: find, replace, insert and delete lines without shell quoting
- Read and write files with correct encoding, including Unicode on Windows
- Directory listing, glob search and content search with structured results
- File and directory transfer in both directions, and archives on the remote host
- Sudo on Linux and macOS; the sudo password is sent on the command's input, never on its command line
- SSH host-key verification: trust on first use, strict mode, pinned fingerprints
- Password or key authentication, including encrypted keys
- Every tool annotated as read-only, additive or destructive
- Destructive directory tools preview by default (dry run)
- Stored credentials are never returned by any tool
- Tool groups: offer a client only the tools it needs
- An Agent Skill ships with each release and teaches an assistant to use the tools well

## Getting Started
- "Connect to my web server and tell me why nginx is failing to start"
- "Find every log file over 100 MB under /var/log on linux-test and show me the list before deleting anything"
- "Change the listen port in /etc/myapp/config.ini to 8443, with a backup first"
- "Start the nightly backup script in the background and tell me when it has finished"
- "Connect to web1 and web2 and show me where their nginx configuration differs"
- Tool: ssh_conn_connect — Connect to a configured host by alias; other connections stay open; reports the OS and what the host supports
- Tool: ssh_cmd_run — Run a command and wait for it; a slow one is handed off and polled
- Tool: ssh_task_launch — Start long work in the background, detached from the connection
- Tool: ssh_file_replace_line — Change one line of a remote file safely

## Tags
ssh, sysadmin, devops, remote-servers, server-management, linux, macos, windows, sudo, sftp, file-transfer, infrastructure, automation, shell

## Documentation URL
https://cygnussystems.github.io/cygnus-ssh-mcp/

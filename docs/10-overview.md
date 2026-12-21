# SSH MCP Server Overview

## What is This?

The SSH MCP Server is a Model Context Protocol (MCP) server that provides SSH-based remote server management capabilities. It enables AI assistants like Claude to connect to and manage remote Linux, macOS and Windows servers (plus BSD, BusyBox and NAS devices, with some limits) through 46 tools. Read the [security model](https://github.com/cygnussystems/cygnus-ssh-mcp/blob/master/SECURITY.md) before connecting it to anything important.

## Key Capabilities

### Connection Management
- Connect to remote hosts using password or key-based authentication
- Host keys are verified: trust on first connect, refuse a changed key (`strict` mode and key pinning available)
- Store and manage host configurations with aliases for easy reference
- Update fields on an existing host in place, or switch to an alternate host
  config file for the session (e.g. separate host lists per project)
- Support for sudo operations with password handling
- Connection status monitoring; a lost connection is detected and reported clearly
- Several connections open at the same time (at most 8); every call names its host, and there is no "current" host - see [Working with Several Hosts](35-multiple-hosts.md)

### Command Execution
- Execute commands with three timeouts: silence (`io_timeout`), elapsed (`wait_timeout`) and a hard cap that kills (`runtime_timeout`)
- No call blocks longer than 50 seconds: a longer command or operation hands back a `handle_id` to poll
- Background task management for long-running operations
- Command history tracking with output retrieval, across all connected hosts
- One operation at a time per host: a long transfer on one host does not block a command on another
- Process monitoring and termination

### File Operations
- Read, write, and transfer files (upload/download via SFTP)
- Pattern-based line searching and replacement
- Block replacement for multi-line edits
- File copy, move, and delete operations
- Most file operations support sudo elevation (edits keep the file's owner and mode)

### Directory Operations
- Create, list, and remove directories
- Glob-based file searching
- Content-based file searching (grep-like)
- Directory size calculation
- Batch file deletion with pattern matching
- Directory copy operations

### Archive Operations
- Create compressed archives (tar.gz, tar on Linux/macOS; zip on Windows)
- Extract archives to specified locations

### System Information
- Host information (CPU, memory, disk, network)
- Connection status and session details
- Sudo access verification

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     MCP Client (Claude)                      │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                    MCP SSH Server                            │
│  ┌─────────────────────────────────────────────────────────┐│
│  │                       server.py                         ││
│  │              (FastMCP Tool Definitions)                 ││
│  └─────────────────────────────────────────────────────────┘│
│                              │                               │
│  ┌─────────────────────────────────────────────────────────┐│
│  │                       client.py                         ││
│  │               (SSH Connection Manager)                  ││
│  └─────────────────────────────────────────────────────────┘│
│                              │                               │
│  ┌──────────┬──────────┬──────────┬──────────┬────────────┐ │
│  │ops/      │ops/      │ops/      │ops/      │ops/        │ │
│  │file.py   │directory │run.py    │task.py   │os_ops.py   │ │
│  │          │.py       │          │          │            │ │
│  └──────────┴──────────┴──────────┴──────────┴────────────┘ │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│          Remote host (Linux, macOS, Windows, ...)            │
│                      (via Paramiko SSH)                      │
└─────────────────────────────────────────────────────────────┘
```

## Tool Categories

| Category | Prefix | Count | Description |
|----------|--------|-------|-------------|
| Connection | `ssh_conn_*` | 6 | Connection and session management |
| Host Config | `ssh_host_*` | 5 | Host configuration management, including updating hosts in place and switching to an alternate config file |
| Commands | `ssh_cmd_*` | 6 | Command execution and history |
| Tasks | `ssh_task_*` | 3 | Background task management |
| Files | `ssh_file_*` | 12 | File operations |
| Directories | `ssh_dir_*` | 11 | Directory operations |
| Archives | `ssh_archive_*` | 2 | Archive operations |
| Meta | `list_tools` | 1 | Lists the tools with a one-line summary each |

46 tools in total. The server can be started with a subset of them (`--tools`, see [Tool Groups](40-tools-reference.md#tool-groups)). Every tool declares MCP annotations (read-only, additive or destructive), so clients can ask for confirmation only where it matters - see the [Tools Reference](40-tools-reference.md#tool-annotations).

## Quick Start

1. **Configure a host** in `~/.mcp_ssh_hosts.toml`:
   ```toml
   ["admin@myserver.com"]
   password = "secretpassword"
   port = 22
   alias = "prod"
   description = "Production server"
   ```

2. **Connect** using the tool:
   ```
   ssh_conn_connect(host="prod")
   ```

3. **Execute commands**, naming the host on every call:
   ```
   ssh_cmd_run(host="prod", command="ls -la /var/log", use_sudo=True)
   ```

See the individual documentation files for detailed information on each topic.

## Documentation Index

- [Installation](15-installation.md) - Install from PyPI
- [Platform Compatibility](20-platform-compatibility.md) - Supported platforms and requirements
- [macOS](MACOS_COMPATIBILITY.md), [Windows](25-windows-support.md), [Alternate Platforms](26-alternate-platforms.md) - platform specifics
- [Host Configuration](30-host-configuration.md) - Host file format and options
- [Working with Several Hosts](35-multiple-hosts.md) - Several connections at once and the `host` parameter
- [Tools Reference](40-tools-reference.md) - Complete tool documentation
- [Command Execution](50-command-execution.md) - Command execution details
- [Process Management](60-process-management.md) - Handle IDs and process concepts
- [Logging](70-logging.md) - Where the server's log goes and what's in it
- [Claude Desktop Setup](80-claude-desktop.md) - Claude Desktop integration
- [Upgrading from 1.x to 2.0](90-upgrading.md) - Breaking changes in 2.0

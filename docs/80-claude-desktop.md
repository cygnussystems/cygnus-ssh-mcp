# Claude Desktop Integration

## Overview

This guide explains how to configure the SSH MCP Server for use with Claude Desktop, enabling Claude to manage remote Linux, macOS and Windows servers via SSH.

## Configuration File Location

Claude Desktop stores MCP server configurations in:

**Windows:**
```
%APPDATA%\Claude\claude_desktop_config.json
```

**macOS:**
```
~/Library/Application Support/Claude/claude_desktop_config.json
```

**Linux** (unofficial builds):
```
~/.config/Claude/claude_desktop_config.json
```

Other MCP clients (Claude Code, Cursor, VS Code, ...) take the same `command` and
`args`; see the [README](https://github.com/cygnussystems/cygnus-ssh-mcp#2-add-to-your-mcp-client)
for each client's file and format.

---

## Basic Configuration

First, install the package:

```bash
pip install cygnus-ssh-mcp
```

Then add the SSH MCP server to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "ssh": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "/path/to/.mcp_ssh_hosts.toml"]
    }
  }
}
```

### Using uvx (No Permanent Install)

Run directly without installing:

```json
{
  "mcpServers": {
    "ssh": {
      "command": "uvx",
      "args": ["cygnus-ssh-mcp", "--config", "/path/to/.mcp_ssh_hosts.toml"]
    }
  }
}
```

---

## Full Configuration Example

```json
{
  "mcpServers": {
    "ssh": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "/home/you/.mcp_ssh_hosts.toml", "--max-wait", "45"],
      "env": {
        "MCP_SSH_HOST_KEY_POLICY": "strict"
      }
    }
  }
}
```

---

## Configuration Options

### Command Line Arguments

| Argument | Description |
|----------|-------------|
| `--config PATH` | Path to host configuration file |
| `--max-output BYTES` | Output kept in memory per command and stream (default 2 MB); the earliest lines beyond it are dropped, and responses say so |
| `--inline-output BYTES` | Most recent output returned inline per stream by `ssh_cmd_run` (default 32 KB); the rest can be paged with `ssh_cmd_output` |
| `--output-memory BYTES` | Total output memory across the command history (default 50 MB) |
| `--max-wait SECONDS` | Max seconds a single `ssh_cmd_run` call blocks before handing off with `status='wait_timeout'` (default 50; `0` disables the cap). Keep it below your MCP client's request timeout - many clients abort tool calls at 60s. |
| `--tools GROUPS` | Which tools to offer: `all` (default) or a comma-separated list of groups - see [Choosing Which Tools Are Offered](#choosing-which-tools-are-offered). Since 2.0.0 |

### Environment Variables

| Variable | Description |
|----------|-------------|
| `MCP_SSH_MAX_WAIT` | Same as `--max-wait` (the command-line flag wins if both are set) |
| `MCP_SSH_MAX_OUTPUT` / `MCP_SSH_INLINE_OUTPUT` / `MCP_SSH_OUTPUT_MEMORY` | Same as `--max-output` / `--inline-output` / `--output-memory` |
| `MCP_SSH_TOOLS` | Same as `--tools` (the command-line flag wins if both are set) |
| `MCP_SSH_HOST_KEY_POLICY` | Default host-key policy for hosts that don't set one: `accept-new` (default), `strict` or `off` - see [Host Key Verification](30-host-configuration.md#host-key-verification) |
| `MCP_SSH_KNOWN_HOSTS` | Path of the server's own known-hosts file (default `~/.mcp_ssh_known_hosts`) |

### Choosing Which Tools Are Offered

The server offers all 46 tools by default. Some clients load every tool's description
into the model's context up front; for those you can offer fewer (since 2.0.0).
`--tools` or `MCP_SSH_TOOLS` takes `all` or a comma-separated list of groups. `core`
is always on, so `--tools files` and `--tools core,files` mean the same.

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
      "args": ["--config", "/path/to/.mcp_ssh_hosts.toml", "--tools", "core,files"]
    }
  }
}
```

This offers 31 tools. The same with the environment variable:

```json
{
  "mcpServers": {
    "ssh": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "/path/to/.mcp_ssh_hosts.toml"],
      "env": {
        "MCP_SSH_TOOLS": "core,files"
      }
    }
  }
}
```

A tool that is left out is not registered: it is missing from the client's tool list
and from `list_tools`. Without `dirs`, for example, list a directory with
`ssh_cmd_run` and `ls`. An unknown group name stops the server at startup (exit code
2); the log names the valid groups.

---

## Host Configuration

Create your host configuration file (e.g., `~/.mcp_ssh_hosts.toml`) - or don't; the
server creates this file automatically on first run if it doesn't exist yet:

```toml
# Production server
["admin@prod.example.com"]
password = "secretPassword"
port = 22
sudo_password = "sudoPass"
alias = "prod"
description = "Production web server"

# Development server
["dev@dev.example.com"]
password = "devPassword"
alias = "dev"
description = "Development environment"
```

Hosts can also be added, updated, or removed at runtime through Claude itself
(`ssh_conn_add_host`, `ssh_host_update`, `ssh_host_remove`), and you can point every
host tool at a different config file for the session with `ssh_host_use_config` -
see [Host Configuration](30-host-configuration.md) for details on both.

**Security:** Ensure this file has restricted permissions:
```bash
chmod 600 ~/.mcp_ssh_hosts.toml
```

---

## Verifying the Setup

After configuring, restart Claude Desktop. You should see:

1. **SSH tools available** in Claude's tool list
2. **Connection capability** - Ask Claude: "Connect to my prod server"
3. **Tool execution** - Ask Claude: "Run `ls -la` on the server"

### Testing Connection
```
User: Connect to prod and show me the system info

Claude: [Uses ssh_conn_connect(host="prod") and ssh_conn_host_info(host="prod")]
Connected to prod.example.com. Here's the system information:
- OS: Debian 12
- CPU: 4 cores
- Memory: 8GB (5GB available)
- Disk: 100GB (60GB free)
```

---

## Troubleshooting

### Server Not Starting

1. **Check paths** - Ensure all paths in config are absolute. On Windows, use
   properly escaped backslashes in JSON (`\\`, not a single `\`) - e.g.
   `"C:\\Users\\yourname\\.mcp_ssh_hosts.toml"`.
2. **Python not on `PATH`** - the most common cause of `"command":
   "cygnus-ssh-mcp"` silently failing to start, or the tool list never appearing.
   Find the full path to the installed executable instead:
   `where cygnus-ssh-mcp` (Windows) or `which cygnus-ssh-mcp` (macOS/Linux), and
   use that directly as `command`:
   ```json
   {
     "mcpServers": {
       "ssh": {
         "command": "C:\\Users\\yourname\\AppData\\Local\\Programs\\Python\\Python312\\Scripts\\cygnus-ssh-mcp.exe",
         "args": ["--config", "C:\\Users\\yourname\\.mcp_ssh_hosts.toml"]
       }
     }
   }
   ```
3. **Test manually** - Run the same command in a terminal. It should print a few
   log lines and then wait (stop it with Ctrl+C); an error here is the reason it
   doesn't start in Claude Desktop:
   ```bash
   cygnus-ssh-mcp --config /path/to/hosts.toml
   ```
4. **Check logs** - Claude Desktop saves the server's log to
   `mcp-server-ssh.log` - see [Logging](70-logging.md) for where

### Tools Not Appearing

1. **Restart Claude Desktop** after config changes
2. **Validate JSON** - Use a JSON validator on your config
3. **Check the server's log** - see [Logging](70-logging.md); a traceback at the start means the server crashed

### Connection Failures

1. **Verify host config** - Check `mcp_ssh_hosts.toml` syntax; section names need quotes: `["user@host"]` (list configured hosts with `ssh_host_list` rather than letting the agent read the file - see [Host Configuration](30-host-configuration.md))
2. **Test SSH manually** - `ssh user@host` should work
3. **Check firewall** - Ensure SSH port is accessible
4. **Verify credentials** - Password may have changed
5. **Host key refused** - the host's SSH key isn't the one recorded earlier; see [Host Key Verification](30-host-configuration.md#host-key-verification) before overriding it

### Permission Errors

1. **sudo operations failing** - Ask Claude to run `ssh_conn_verify_sudo`; set `sudo_password` with `ssh_host_update` or in the file
2. **File access denied** - May need `use_sudo=True`
3. **Host config not found** - Check file path and permissions

---

## Security Recommendations

Read the [security model](https://github.com/cygnussystems/cygnus-ssh-mcp/blob/master/SECURITY.md) first. In short:

1. **Least privilege** - connect as a dedicated non-root user, with scoped sudo or none
2. **Keep approval prompts on** - for commands and anything destructive; the tools carry annotations so the client can tell reading from changing
3. **Secure host config file** - chmod 600 (the server sets this itself)
4. **Prefer SSH keys** - and give `sudo_password` only to the hosts where sudo is needed (the login password is never used for sudo)
5. **Limit server access** - Only configure necessary hosts
6. **Leave host-key checking on** - the default, or `strict` for important hosts

---

## Example Interactions

Several hosts can be connected at the same time. Claude connects each one once and
names the host on every tool call; see
[Working with Several Hosts](35-multiple-hosts.md).

### Basic Server Management
```
User: Connect to prod and check disk space

Claude: [Connects and runs df -h]
Disk usage on prod.example.com:
- / (root): 45% used (27GB of 60GB)
- /home: 12% used (2GB of 16GB)
```

### File Operations
```
User: Read the nginx config on prod

Claude: [Uses ssh_file_read or ssh_cmd_run with cat]
Here's /etc/nginx/nginx.conf:
[file contents...]
```

### Process Management
```
User: Restart the web service on prod

Claude: [Uses ssh_cmd_run with sudo]
Restarted nginx service. Current status: active (running)
```

### Two Hosts at Once
```
User: Is the nginx version on dev the same as on prod?

Claude: [Connects to dev as well; prod stays connected. Runs nginx -v on both]
Yes: both run nginx 1.22.1.
```

---

## Multiple Servers

One server instance is enough to work on several hosts: since 2.0.0 it keeps up to 8
connections open at the same time (see
[Working with Several Hosts](35-multiple-hosts.md)). Separate instances are still
useful to keep host lists apart, for example for different environments:

```json
{
  "mcpServers": {
    "ssh-prod": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "/path/to/prod_hosts.toml"]
    },
    "ssh-dev": {
      "command": "cygnus-ssh-mcp",
      "args": ["--config", "/path/to/dev_hosts.toml"]
    }
  }
}
```

Each instance has its own connections and its own host file. Or use a single server with all hosts in one config file and use aliases to distinguish them - or switch host files within a session with `ssh_host_use_config`.

# Installation

## Requirements

- Python 3.10 or higher
- pip or uv package manager

## Install from PyPI

```bash
pip install cygnus-ssh-mcp
```

Or with [uv](https://docs.astral.sh/uv/):

```bash
uv pip install cygnus-ssh-mcp
```

!!! note "Intel Macs: `Failed to build bcrypt`"
    On an Intel (x86_64) Mac, pip may try to compile the newest `bcrypt` from source,
    which fails without a Rust toolchain. Tell pip to take the newest version that
    comes prebuilt instead:

    ```bash
    pip install --prefer-binary cygnus-ssh-mcp
    ```

## Run without Installing

Use `uvx` to run directly without permanent installation:

```bash
uvx cygnus-ssh-mcp --config ~/.mcp_ssh_hosts.toml
```

This downloads and runs the latest version each time.

## Verify Installation

```bash
cygnus-ssh-mcp --help
```

Expected output:
```
usage: cygnus-ssh-mcp [-h] [--config CONFIG] [--max-wait MAX_WAIT]
                      [--max-output MAX_OUTPUT]
                      [--inline-output INLINE_OUTPUT]
                      [--output-memory OUTPUT_MEMORY] [--tools TOOLS]

SSH MCP Server

options:
  -h, --help            show this help message and exit
  --config CONFIG       Path to SSH hosts configuration file (TOML format)
  --max-wait MAX_WAIT   Max seconds a single ssh_cmd_run call blocks before
                        handing off with status='wait_timeout' (default:
                        $MCP_SSH_MAX_WAIT or 50; 0 disables the cap)
  --max-output MAX_OUTPUT
                        Output kept in memory per command and stream, in
                        bytes; the earliest lines beyond it are dropped
                        (default: $MCP_SSH_MAX_OUTPUT or 2097152 = 2 MB)
  --inline-output INLINE_OUTPUT
                        Most recent output returned inline per stream by
                        ssh_cmd_run, in bytes; the rest can be paged with
                        ssh_cmd_output (default: $MCP_SSH_INLINE_OUTPUT or
                        32768)
  --output-memory OUTPUT_MEMORY
                        Total output memory across the command history, in
                        bytes (default: $MCP_SSH_OUTPUT_MEMORY or 52428800 =
                        50 MB)
  --tools TOOLS         Which tools to offer: 'all' (default) or a comma-
                        separated list of groups - core (always on: connect,
                        host settings, commands, background tasks, file
                        transfer), history, files, dirs, archives. Fewer tools
                        means less for a client that loads every tool
                        description up front (default: $MCP_SSH_TOOLS or all)
```

`--tools` is new in 2.0.0: see
[Choosing Which Tools Are Offered](80-claude-desktop.md#choosing-which-tools-are-offered).

## Uninstalling / Upgrading

```bash
pip uninstall cygnus-ssh-mcp
pip install --upgrade cygnus-ssh-mcp
```

Upgrading from 1.x to 2.0 changes how the tools are called (every remote call names
its host): read [Upgrading from 1.x to 2.0](90-upgrading.md) first.

If you installed with `uv tool install cygnus-ssh-mcp` instead of pip, use
`uv tool uninstall cygnus-ssh-mcp` / `uv tool upgrade cygnus-ssh-mcp`. `uvx` doesn't
persist an install at all - it re-fetches the latest version on every run, so
there's nothing to uninstall and no separate upgrade step.

Uninstalling only removes the Python package - your host config file
(`~/.mcp_ssh_hosts.toml`) and any Claude Desktop config changes are left in place,
since they may contain saved credentials or configuration you want to keep. Remove
them yourself if you no longer need them.

## Claude Desktop Configuration

After installation, add to your `claude_desktop_config.json`:

**Using pip install:**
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

**Using uvx (no permanent install):**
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

See [Claude Desktop Setup](80-claude-desktop.md) for detailed configuration options.

Note: none of the `--config` paths above need to already exist - the server creates
an empty host configuration file at that path (with secure `0o600` permissions) the
first time it starts if nothing is there yet. See
[Host Configuration](30-host-configuration.md) for the exact lookup order and
auto-creation behavior.

## Next Steps

1. [Add your first host](30-host-configuration.md)
2. [Configure Claude Desktop](80-claude-desktop.md)
3. [Work with several hosts](35-multiple-hosts.md)
4. [Review available tools](40-tools-reference.md)

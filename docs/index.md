# cygnus-ssh-mcp

**An SSH MCP server for AI assistants** — lets Claude and other MCP clients administer
your Linux, macOS, and Windows servers with 46 specialized tools. Before you connect it
to anything important, read the
[security model](https://github.com/cygnussystems/cygnus-ssh-mcp/blob/master/SECURITY.md).

This site covers detailed usage docs. For installation quick-start, feature
highlights, and the full tool list, see the
[project README](https://github.com/cygnussystems/cygnus-ssh-mcp) on GitHub.

## Getting Started

- **[Overview](10-overview.md)** — what this project is and how it's organized
- **[Installation](15-installation.md)** — pip/uvx install, uninstalling/upgrading, Claude Desktop setup
- **[Host Configuration](30-host-configuration.md)** — the TOML host file: locations, fields, security
- **[Working with Several Hosts](35-multiple-hosts.md)** — several connections at once, the `host` parameter on every call
- **[Upgrading from 1.x to 2.0](90-upgrading.md)** — the breaking changes in 2.0 and what to change

## Platform Guides

- **[Platform Compatibility](20-platform-compatibility.md)** — what's supported where
- **[macOS Compatibility](MACOS_COMPATIBILITY.md)** — macOS-specific notes
- **[Windows Support](25-windows-support.md)** — OpenSSH setup, PowerShell quirks, troubleshooting
- **[Alternate Platforms (flex)](26-alternate-platforms.md)** — FreeBSD, Alpine, OpenWrt, Synology and other non-standard SSH targets

## Using the Tools

- **[Tools Reference](40-tools-reference.md)** — every tool, grouped by category
- **[Command Execution](50-command-execution.md)** — how commands run, timeouts, long operations, sudo
- **[Process Management](60-process-management.md)** — background tasks, killing processes
- **[Logging](70-logging.md)** — where the server's log goes and what's in it
- **[Claude Desktop Setup](80-claude-desktop.md)** — configuration reference and troubleshooting

## Links

- [GitHub Repository](https://github.com/cygnussystems/cygnus-ssh-mcp)
- [PyPI Package](https://pypi.org/project/cygnus-ssh-mcp/)
- [Issue Tracker](https://github.com/cygnussystems/cygnus-ssh-mcp/issues)

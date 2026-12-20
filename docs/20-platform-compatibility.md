# Platform Compatibility

## Overview

This SSH MCP server enables remote server management via SSH. This document describes platform compatibility for both the **client** (machine running the MCP server) and the **target** (remote machine being connected to).

## Compatibility Matrix

| Client (Local) | Target (Remote) | Status |
|----------------|-----------------|--------|
| Windows | Linux | Fully supported |
| macOS | Linux | Fully supported |
| Linux | Linux | Fully supported |
| Windows | macOS | Fully supported |
| macOS | macOS | Fully supported |
| Linux | macOS | Fully supported |
| Windows | Windows Server 2016+ | Fully supported |
| macOS | Windows Server 2016+ | Fully supported |
| Linux | Windows Server 2016+ | Fully supported |
| Any | Windows Server 2012 R2 | Not supported |
| Any | FreeBSD, BusyBox systems (Alpine, OpenWrt), Synology DSM | Supported with limits (capability-gated) - see [Alternate Platforms](26-alternate-platforms.md) |

## Client-Side Requirements

The MCP server can run on **Windows, macOS, or Linux**. Requirements:

- Python 3.10 - 3.13
- Network access to the target's SSH port

Paramiko and the other dependencies are installed with the package.

The client platform does not affect functionality since all operations use the Paramiko SSH library, which is cross-platform.

## Target Requirements by Platform

### Linux

Any distribution with an SSH server, `bash` and GNU coreutils works without special
setup. The full test suite runs against Debian 12; other mainstream distributions
(Ubuntu, RHEL-family, Amazon Linux, ...) use the same tools and are expected to behave
the same. Systems with a BusyBox userland (Alpine, OpenWrt) also connect as Linux but
have limits - see [Alternate Platforms](26-alternate-platforms.md).

### macOS

macOS 10.15 (Catalina) and later are supported; the full test suite runs against macOS 14. Remote Login must be enabled in System Settings.

See [MACOS_COMPATIBILITY.md](MACOS_COMPATIBILITY.md) for macOS-specific details.

### Windows

Windows Server 2016 and later, and Windows 10/11, are supported; the full test suite runs against Windows Server 2016. Requires:
- PowerShell 5.0 or later (built-in on supported versions)
- OpenSSH Server enabled

See [25-windows-support.md](25-windows-support.md) for Windows-specific details including:
- Supported versions and requirements
- Behavioral differences from Linux/macOS
- Known limitations
- Troubleshooting guide

## Architecture

The codebase uses platform-specific operation classes:

```
SshFileOperations
├── SshFileOperations_Linux
├── SshFileOperations_Mac
└── SshFileOperations_Win

SshDirectoryOperations
├── SshDirectoryOperations_Linux
├── SshDirectoryOperations_Mac
└── SshDirectoryOperations_Win

SshRunOperations
├── SshRunOperations_Linux (also used for macOS)
└── SshRunOperations_Win

SshTaskOperations
├── SshTaskOperations_Linux (also used for macOS)
└── SshTaskOperations_Win

SshOsOperations
├── SshOsOperations_Linux
├── SshOsOperations_Mac
└── SshOsOperations_Win
```

The correct operation class is automatically selected based on the detected OS during SSH connection.

`flex` targets don't get their own classes - they reuse the Linux run/task
operations and the Mac file/dir/os operations as-is (the same composition
macOS itself uses), wrapped in a capability gate that blocks only the
specific methods a confirmed-missing capability would break. See
[Alternate Platforms](26-alternate-platforms.md) for details.

## Platform Detection

When connecting, the server automatically detects the remote OS:

1. **Linux**: Detected via `uname -s` returning "Linux"
2. **macOS**: Detected via `uname -s` returning "Darwin"
3. **Windows**: Detected via `echo %OS%` returning "Windows_NT"
4. **`flex`**: Any other target where `uname -s` succeeds but returns something
   else (e.g. `FreeBSD`) - see [Alternate Platforms](26-alternate-platforms.md)

`ssh_conn_connect` and `ssh_conn_status` report the detected OS as `os_type`
(`linux`, `macos`, `windows` or `flex`); `ssh_conn_connect` and `ssh_conn_host_info`
add a `system` block with the OS name and version read from the host.

## Key Differences by Platform

| Feature | Linux | macOS | Windows |
|---------|-------|-------|---------|
| Shell | bash | bash/zsh | PowerShell |
| Elevation | `sudo` | `sudo` | Run as Administrator |
| Path separator | `/` | `/` | `\` |
| Archive format | `.tar.gz` | `.tar.gz` | `.zip` |
| Permissions | Unix octal | Unix octal | ACLs |
| Background tasks | `nohup &` | `nohup &` | WMI process creation |
| `cwd` parameter of `ssh_cmd_run` | Yes | Yes | No |
| Unicode in command output | Yes | Yes | Use `ssh_file_read` for file contents |

## Unsupported Platforms

The following are explicitly not supported:

- **Windows Server 2012 R2 and earlier**: Requires PowerShell 5.0+
- **Windows 8.1 and earlier**: Requires PowerShell 5.0+
- Any device that doesn't respond to a basic shell command over SSH at all
  (no `uname`, or the account is denied shell access entirely post-auth)

**FreeBSD, embedded Linux (routers, NAS, BusyBox-based systems), and other
non-standard POSIX targets** are handled via the `flex` platform and a
capability-probing system. Alpine, OpenWrt, FreeBSD and Synology DSM are tested
with their own suite; other devices are best-effort - see
[Alternate Platforms](26-alternate-platforms.md) for what's supported and what isn't.

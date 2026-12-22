# Upgrading from 1.x to 2.0

2.0.0 changes how connections work, and it breaks existing callers. Up to 1.7 the
server held one connection and every tool acted on it. Now several connections stay
open side by side and every call names its host. See
[Working with Several Hosts](35-multiple-hosts.md) for the full description.

The command-line options and the MCP client configuration stay the same. The tools
are called differently, and one thing changes in the hosts file: the login password is
no longer used for sudo (see [The Hosts File](#the-hosts-file-sudo-needs-sudo_password)).

## Breaking Changes

| What was (1.x) | What is now (2.0) | What to change |
|----------------|-------------------|----------------|
| Tools acted on the host last connected | Every tool that acts on a remote machine requires `host`: the alias or `user@host` key, as given to `ssh_conn_connect`. There is no current host | Add `host="<alias>"` to every remote call. A call without it fails and runs nothing |
| `ssh_conn_connect` to another host closed the previous connection | It opens a connection and leaves the others open (at most 8) | If you relied on the old connection being closed, close it with `ssh_host_disconnect(host=...)` |
| `ssh_conn_connect` to the connected host reconnected | It returns the host's information with `already_connected: true` and does not reconnect | To force a new connection, call `ssh_host_disconnect(host=...)` first |
| `ssh_conn_status()` returned the connection's user, working directory and OS | Without `host` it lists the open connections: `{'connections': [...], 'count'}` | Call `ssh_conn_status(host=...)` for one connection's details |
| `ssh_conn_is_connected()` took no parameter | `ssh_conn_is_connected(host)` requires `host`; `false` for a host that was never connected | Pass the host |
| `ssh_host_disconnect()` closed the one connection; `disconnected_from` was one `user@host` string | `ssh_host_disconnect(host=...)` closes one connection; without `host` it closes all. `disconnected_from` is a list of host names (the alias where a host has one), and `still_open` (a list) was added | Pass `host` to close one connection, and read `disconnected_from` as a list |
| `ssh_cmd_check_status` also accepted a background task's PID | It accepts handle IDs only. An unknown handle returns `status: "not_found"` with an explanation | Use `ssh_task_status(host=..., pid=..., wait_seconds=...)` for a PID |
| `ssh_cmd_history` and `ssh_cmd_clear_history` worked on the one connection | Without `host` they cover all open connections; with `host`, one. History entries have a `host` field | Pass `host` to limit them to one connection |
| Handle IDs counted from 1 for each connection | Handle IDs are unique across all connections, so `ssh_cmd_check_status`, `ssh_cmd_output` and `ssh_cmd_kill` take no `host` | Nothing, unless you relied on the numbering |
| One operation at a time for the whole server | One operation at a time per host. `busy` only concerns the host named in the message | Nothing |
| `ssh_conn_connect(host_name=...)`, `ssh_host_update(host_name=...)`, `ssh_host_remove(host_name=...)` | The parameter is called `host` on all three | Rename `host_name` to `host`. The old name is still accepted, but it is no longer in the tools' schemas |

`ssh_conn_add_host(user=..., host=...)` is unchanged: there `host` is the hostname or
address of the new entry.

## The Hosts File: sudo Needs `sudo_password`

Up to 1.7.x, a host with a `password` and no `sudo_password` had its login password
sent to sudo. 2.0 never does that: sudo with a password needs the host's own
`sudo_password`. Hosts with passwordless sudo, and hosts that already have a
`sudo_password`, are unaffected.

For every host where `use_sudo` should keep working with a password, add the line:

```toml
["admin@192.168.1.100"]
password = "secret"
sudo_password = "secret"      # new: the same value, if that is your sudo password
```

Until then `use_sudo=True` on that host returns `sudo_required`, runs nothing, and
says that the entry needs a `sudo_password`. `ssh_conn_verify_sudo(host=...)` reports
the same with `usable_now: false`.

## New in 2.0

- `ran_on` in every remote tool's dictionary result: the host the call ran on.
- `use_as_host`, `already_connected` and `open_connections` in the connect result.
- A lost connection affects only its host. The others stay open, and the error names
  the host to reconnect.
- Tool groups: `--tools` / `MCP_SSH_TOOLS` offers a subset of the 46 tools. The
  default is all of them. See
  [Tool Groups](40-tools-reference.md#tool-groups).
- From the unreleased 1.7.2: `line_endings` on `ssh_file_transfer`, a warning when
  CRLF text is uploaded unchanged to a Linux or macOS host, a check that a `keyfile`
  setting is an existing file, and parameter names a model commonly guesses (`cmd`
  for `command`, `sudo` for `use_sudo`, ...) are understood.

## Before and After

1.x:

```
ssh_conn_connect(host_name="web1")
ssh_cmd_run(command="uptime")
ssh_conn_connect(host_name="web2")      # closed web1
ssh_cmd_run(command="uptime")
ssh_host_disconnect()
```

2.0:

```
ssh_conn_connect(host="web1")
ssh_conn_connect(host="web2")           # web1 stays open
ssh_cmd_run(host="web1", command="uptime")
ssh_cmd_run(host="web2", command="uptime")
ssh_host_disconnect()                   # closes both
```

## If You Use the Agent Skill

Install the skill that ships with the 2.0.0 release. The 1.x skill tells the agent to
call the tools without `host`, and those calls fail on a 2.0 server.

## If You Ran Two Instances to Reach Two Hosts

One instance is enough now. You can keep separate instances to keep host lists apart;
each has its own connections.

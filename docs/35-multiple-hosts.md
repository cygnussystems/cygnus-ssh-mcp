# Working with Several Hosts

Since 2.0.0 the server keeps several SSH connections open at the same time. Up to 1.7
it held one: connecting to another host closed the previous connection, and every
tool acted on "the current host". Now there is no current host. You connect each host
once, and every call says which host it is for.

If you are coming from 1.x, see [Upgrading from 1.x to 2.0](90-upgrading.md).

## The Rules in Short

1. **Connect each host once** with `ssh_conn_connect(host=...)`. The other
   connections stay open.
2. **Name the host on every call.** Every tool that acts on a remote machine has a
   required `host` parameter: the alias or `user@host` key, as given to
   `ssh_conn_connect`.
3. **Nothing connects automatically.** A call to a host that is not connected fails
   and runs nothing.
4. **Every result says where it ran**: `ran_on` in each remote tool's dictionary
   result.

## Connecting

```
ssh_conn_connect(host="web1")
ssh_conn_connect(host="web2")
```

Each call opens one connection and leaves the others open. The result includes:

| Field | Meaning |
|-------|---------|
| `use_as_host` | What to pass as `host` on every other call for this machine: the alias if the host has one, else its `user@host` key |
| `already_connected` | `true` if the host was already connected. Nothing was reconnected; you get its information again |
| `open_connections` | The `host` value of every open connection, this one included |

Connecting to a host that is already connected is harmless. If its connection turns
out to be dead, it is dropped and a new one is opened.

**The limit is 8 open connections.** A further connect fails with:

```
Can't connect to web9: 8 connections are open, which is the limit. Close one with
ssh_host_disconnect(host=...) first. Open connections: web1, web2, ...
```

Connects take turns: a second `ssh_conn_connect` while one is still in progress
returns a `busy` error. Retry it a moment later.

## Naming the Host

`host` is the first parameter of every tool that works on a remote machine:

```
ssh_cmd_run(host="web1", command="uptime")
ssh_file_read(host="web2", file_path="/etc/nginx/nginx.conf")
ssh_task_status(host="web1", pid=12345)
```

Both the alias and the `user@host` key work, whichever you connected with. The
result's `ran_on` names the host the call ran on.

A few tools differ:

| Tools | `host` |
|-------|--------|
| `ssh_conn_status`, `ssh_host_disconnect`, `ssh_cmd_history`, `ssh_cmd_clear_history` | Optional. Without it they cover all open connections |
| `ssh_cmd_check_status`, `ssh_cmd_output`, `ssh_cmd_kill` | None. They find the host from the `handle_id` |
| `list_tools`, `ssh_host_list`, `ssh_host_use_config` | None. They don't touch a remote machine |
| `ssh_conn_add_host` | Here `host` is the hostname or IP address of the new entry, not a connection |

## What Is Connected?

`ssh_conn_status()` without `host` lists the open connections:

```json
{
  "connections": [
    {
      "host": "web1",
      "key": "admin@web1.example.com",
      "alias": "web1",
      "user": "admin",
      "address": "web1.example.com",
      "os_type": "linux",
      "connected_since": "2026-12-21T09:14:03.512345+00:00",
      "busy": null
    },
    {
      "host": "web2",
      "key": "admin@web2.example.com",
      "alias": "web2",
      "user": "admin",
      "address": "web2.example.com",
      "os_type": "linux",
      "connected_since": "2026-12-21T09:14:09.184220+00:00",
      "busy": "ssh_dir_transfer"
    }
  ],
  "count": 2
}
```

`host` is the value to pass as `host`. `busy` is the tool that is running an operation
on that host, or `null`. This list comes from the server's own state and costs no
round trip. To check that a connection really works, use
`ssh_conn_is_connected(host="web1")`: it makes a real round trip, and returns `false`
for a dead connection and for a host that was never connected.

`ssh_conn_status(host="web1")` returns that one connection's user, working directory
and OS type.

## Disconnecting

```
ssh_host_disconnect(host="web2")   # close one
ssh_host_disconnect()              # close all
```

```json
{
  "status": "success",
  "message": "Disconnected from web2",
  "was_connected": true,
  "disconnected_from": ["web2"],
  "still_open": ["web1"]
}
```

`disconnected_from` and `still_open` are lists. `was_connected` is `false` when there
was nothing to close. A command still running on a closed connection keeps running on
the host, but its output is no longer collected and its handle is gone.

You don't have to disconnect to switch hosts, and there is no reason to: keep the
connections open and name the host you mean.

## When the Host Is Missing, Unknown or Not Connected

In all three cases nothing runs, and the message lists the open connections so the
call can be corrected.

**No `host` given.** The call is rejected before it reaches the tool, with the open
connections and the tool's parameter list:

```
ssh_cmd_run needs 'host'. 'host' is the connected host this call is for: the alias or
'user@host' given to ssh_conn_connect. Open connections: web1, web2. Parameters of
ssh_cmd_run: host (required), command (required), io_timeout, runtime_timeout,
use_sudo, cwd, wait_timeout.
```

An empty `host` gets:

```
This tool needs `host`: the alias or 'user@host' key of the connected host to act on.
Open connections: web1, web2.
```

**Unknown host** (not an open connection and not in the hosts file):

```
Unknown host 'web3': it is not an open connection and not a configured host (see
ssh_host_list). Nothing was run. Open connections: web1, web2.
```

Host names are matched the same way everywhere, for open connections and for the hosts
file: exactly first, then ignoring upper/lower case and surrounding spaces, as long as
only one host can be meant. A name that is close to a configured one, or the bare
address of one, is not accepted but suggested:

```
Unknown host '192.168.1.38': it is not an open connection and not a configured host
(see ssh_host_list). Did you mean alpine-test (claude@192.168.1.38)? Nothing was run.
```

**Configured, but not connected:**

```
Not connected to db1: nothing was run. Connect first with ssh_conn_connect(host='db1').
Open connections: web1, web2.
```

If that host's connection was lost earlier, the message also says so: `(Its previous
connection was lost at <time>: <reason>.)`.

The server never falls back to another host. A call names its host or it fails.

## One Operation at a Time, per Host

Each connection runs one operation at a time. A second operation on the same host
while one is running fails at once with a `busy` error that names the running tool
and its handle:

```
busy: ssh_dir_transfer (direction='upload', ...) is still running on web2 as
handle_id=1000004, started 2026-12-21T09:20:11+00:00. One operation runs at a time per
host. Poll it with ssh_cmd_check_status(handle_id=1000004) and retry after it finishes
- do not start it again. Status tools (ssh_cmd_check_status, ssh_cmd_history,
ssh_task_status, ssh_conn_is_connected) and other hosts keep working meanwhile.
```

Other hosts are not affected: while `web2` uploads a directory, a command on `web1`
runs normally. Up to 1.7 the limit was one operation for the whole server.

As before, a command that `ssh_cmd_run` handed off (`io_timeout` / `wait_timeout`)
does not count as a running operation, and background tasks started with
`ssh_task_launch` never do. See
[Command Execution](50-command-execution.md#concurrency).

## Handles

A command's `handle_id` is unique across all connections, so the handle tools need no
`host`:

```
ssh_cmd_check_status(handle_id=17, wait_seconds=10)
ssh_cmd_output(handle_id=17)
ssh_cmd_kill(handle_id=17)
```

A handle lives in its connection's history. It is gone once that connection was closed
or lost, after a reconnect to that host, or once `ssh_cmd_clear_history` removed it.
`ssh_cmd_check_status` then returns `status: "not_found"` with an explanation:

```
No command with handle_id=17 on any open connection. A command's handle lives in its
connection's history: it is gone once that connection was closed or lost, or after a
reconnect to that host (which starts a new history), or once ssh_cmd_clear_history
removed it. ssh_cmd_history() lists the handles that exist. Open connections: web1.
If this is the PID of a background task, use ssh_task_status(host=..., pid=...,
wait_seconds=...) instead.
```

A PID is not a handle. PIDs belong to a host, so background tasks are checked with
`ssh_task_status(host="web1", pid=12345)`.

## History across Hosts

```
ssh_cmd_history(limit=10)                 # all open connections, merged by start time
ssh_cmd_history(host="web1", limit=10)    # one host
```

Every entry has a `host` field naming the connection it ran on.
`ssh_cmd_clear_history()` clears the history of all open connections,
`ssh_cmd_clear_history(host="web1")` of one. The history of a connection that was
closed or lost is gone with it. With no connection open, both tools fail with a
message saying so.

## A Lost Connection

A lost connection affects only its host. The failing call returns:

```
CONNECTION_LOST: the SSH connection to web2 is gone (<reason>). Reconnect with
ssh_conn_connect(host='web2'). If the call that failed could have changed something on
the host, check whether it took effect before running it again - it may have completed,
partly completed, or not run at all. Other open connections are not affected.
```

The dead connection is dropped; its command history and handles go with it. Calls to
the other hosts keep working. Later calls to the lost host get the "Not connected"
message above until you connect it again.

A connect that fails (wrong password, unreachable host, refused host key) is not a
lost connection: the error names the host the connect was for, and the connections
that are open stay open.

## Worked Example: Two Web Servers

The task: `web2` behaves differently from `web1`. Compare their nginx configuration,
then copy the working file from `web1` to `web2`.

Connect both, once:

```
ssh_conn_connect(host="web1")
ssh_conn_connect(host="web2")
# the second result has: "use_as_host": "web2", "open_connections": ["web1", "web2"]
```

Compare. Each call names its host, and each result confirms it in `ran_on`:

```
ssh_cmd_run(host="web1", command="nginx -v 2>&1; md5sum /etc/nginx/nginx.conf")
# {"status": "success", "output": "nginx version: nginx/1.22.1\n3f2a...  /etc/nginx/nginx.conf", "ran_on": "web1", ...}

ssh_cmd_run(host="web2", command="nginx -v 2>&1; md5sum /etc/nginx/nginx.conf")
# {"status": "success", "output": "nginx version: nginx/1.22.1\n9c41...  /etc/nginx/nginx.conf", "ran_on": "web2", ...}
```

Same version, different file. Look at the difference:

```
ssh_file_find_lines_with_pattern(host="web1", file_path="/etc/nginx/nginx.conf", pattern="worker_connections")
ssh_file_find_lines_with_pattern(host="web2", file_path="/etc/nginx/nginx.conf", pattern="worker_connections")
```

Copy the file from `web1` to `web2`. There is no host-to-host copy: download from one,
upload to the other. Back up the old file on `web2` first:

```
ssh_file_transfer(host="web1", direction="download",
                  local_path="/tmp/nginx.conf.web1", remote_path="/etc/nginx/nginx.conf")

ssh_file_copy(host="web2", source_path="/etc/nginx/nginx.conf",
              destination_path="/etc/nginx/nginx.conf.bak", append_timestamp=True, use_sudo=True)

ssh_file_transfer(host="web2", direction="upload",
                  local_path="/tmp/nginx.conf.web1", remote_path="/etc/nginx/nginx.conf", use_sudo=True)
```

Test and reload on `web2` only:

```
ssh_cmd_run(host="web2", command="nginx -t && systemctl reload nginx", use_sudo=True)
```

When the work is done:

```
ssh_host_disconnect()
# {"status": "success", "disconnected_from": ["web1", "web2"], "still_open": [], ...}
```

## Several Server Instances

Before 2.0.0, working on two hosts at once meant configuring two instances of the
server in the MCP client. That is no longer needed. Separate instances are still
useful to keep host lists apart (for example production and development, each with
its own `--config` file); see
[Claude Desktop Setup](80-claude-desktop.md#multiple-servers).

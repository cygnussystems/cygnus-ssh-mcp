"""2.0.0 on real machines: two connections open at once.

Uses two of the limited-platform hosts (they have their own credentials and scratch
directories, and nothing here touches the main suite's workspace). Skipped unless both
have credentials in testing_mcp/.env. Never the production NAS.
"""
import asyncio
import json
import time

import pytest
from fastmcp import Client

import host_default
from conftest import _credentials
from cygnus_ssh_mcp import server

PAIR = ('freebsd', 'alpine')


def _json(result):
    return json.loads(result.content[0].text)


@pytest.fixture
def pair():
    creds = [_credentials(name) for name in PAIR]
    if not all(creds):
        pytest.skip(f"needs credentials for {PAIR} in testing_mcp/.env")
    return creds


async def _call(client, tool, params):
    return _json(await host_default.call_without_default(client, tool, params))


@pytest.mark.asyncio
async def test_two_real_hosts_side_by_side(pair):
    a, b = (f"{c['user']}@{c['host']}" for c in pair)
    async with Client(server.mcp) as client:
        try:
            for creds in pair:
                await client.call_tool("ssh_conn_add_host", creds)
            first = await _call(client, "ssh_conn_connect", {"host": a})
            second = await _call(client, "ssh_conn_connect", {"host": b})
            assert first['status'] == second['status'] == 'success'
            assert second['open_connections'] == [a, b]          # the first one stayed open

            # each call reaches the host it names
            names = {}
            for host in (a, b, a, b):
                r = await _call(client, "ssh_cmd_run", {"host": host, "command": "uname -s; hostname"})
                assert r['status'] == 'success' and r['ran_on'] == host
                names.setdefault(host, set()).add(r['output'])
            assert all(len(outputs) == 1 for outputs in names.values())
            assert names[a] != names[b], names

            # a file written on one host exists only there
            path = f"/tmp/mcp_two_hosts_{int(time.time())}.txt"
            w = await _call(client, "ssh_file_write", {"host": a, "file_path": path, "content": "only here\n"})
            assert w.get('success') is not False and w['ran_on'] == a, w
            assert (await _call(client, "ssh_file_stat", {"host": a, "path": path}))['exists'] is True
            assert (await _call(client, "ssh_file_stat", {"host": b, "path": path}))['exists'] is False

            # a long command on one host does not hold up the other
            started = time.time()
            slow = asyncio.create_task(_call(client, "ssh_cmd_run", {"host": a, "command": "sleep 5; echo slow-done"}))
            await asyncio.sleep(0.5)
            quick = await _call(client, "ssh_cmd_run", {"host": b, "command": "echo quick"})
            quick_after = time.time() - started
            busy = await _call(client, "ssh_cmd_run", {"host": a, "command": "echo second"})
            assert quick['status'] == 'success' and quick_after < 4, quick_after
            assert busy['status'] == 'busy' and a in busy['error']
            slow = await slow
            assert slow['status'] == 'success' and "slow-done" in slow['output']

            # handles are unique and find their host
            assert slow['handle_id'] != quick['handle_id']
            assert (await _call(client, "ssh_cmd_check_status",
                                {"handle_id": slow['handle_id'], "wait_seconds": 0.1}))['ran_on'] == a

            # closing one leaves the other working
            await _call(client, "ssh_cmd_run", {"host": a, "command": f"rm -f {path}"})
            closed = await _call(client, "ssh_host_disconnect", {"host": a})
            assert closed['disconnected_from'] == [a] and closed['still_open'] == [b]
            with pytest.raises(Exception) as info:
                await _call(client, "ssh_cmd_run", {"host": a, "command": "id"})
            assert "Not connected" in str(info.value)
            assert (await _call(client, "ssh_cmd_run", {"host": b, "command": "id"}))['status'] == 'success'
        finally:
            await host_default.call_without_default(client, "ssh_host_disconnect", {})

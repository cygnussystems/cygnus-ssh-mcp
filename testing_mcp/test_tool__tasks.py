import pytest
import json
import logging
import time
import asyncio
from conftest import print_test_header, print_test_footer, make_connection, disconnect_ssh, extract_result_text, skip_on_windows

# Skip all tests in this module on Windows (uses Linux-specific background task commands)
pytestmark = skip_on_windows
from cygnus_ssh_mcp.server import mcp
from fastmcp import Client

# Configure logging
logger = logging.getLogger(__name__)

@pytest.mark.asyncio
async def test_ssh_launch_task(mcp_test_environment):
    """Test launching background tasks, checking status, and killing tasks."""
    print_test_header("Testing 'ssh_task_launch', 'ssh_task_status', 'ssh_task_kill' tools")
    logger.info("Starting SSH task management test")
    
    async with Client(mcp) as client:
        try:
            # Ensure we have a connection
            assert await make_connection(client), "Failed to establish SSH connection"
            logger.info("SSH connection established for task management test")
            
            # Test launching a background task
            logger.info("Launching a background task")
            launch_params = {
                "command": "sleep 30 && echo 'Task completed' > /tmp/task_output.txt", # Increased sleep duration
                "stdout_log": "/tmp/task_stdout.log",
                "stderr_log": "/tmp/task_stderr.log",
                "log_output": True
            }
            
            launch_result = await client.call_tool("ssh_task_launch", launch_params)
            logger.info(f"launch_task result: {launch_result}")
            
            # Verify launch_task result
            launch_json = json.loads(extract_result_text(launch_result))
            assert 'pid' in launch_json, "Result should include PID"
            pid = launch_json['pid']
            assert isinstance(pid, int) and pid > 0, "PID should be a positive integer"
            
            # Test task_status
            logger.info(f"Checking status of task with PID {pid}")
            status_params = {
                "pid": pid
            }
            
            # Allow a brief moment for the process to be fully registered
            time.sleep(0.5) # This sleep is for local test script, not for the remote command
            
            status_result = await client.call_tool("ssh_task_status", status_params)
            logger.info(f"task_status result: {status_result}")
            
            # Verify task_status result
            status_json = json.loads(extract_result_text(status_result))
            assert 'status' in status_json, "Result should include status"
            assert status_json['status'] == 'running', f"Task should be running, got {status_json['status']}"
            
            # Test task_kill
            logger.info(f"Killing task with PID {pid}")
            kill_params = {
                "pid": pid,
                "signal": 15,  # SIGTERM
                "force": True, # This implies force_kill_signal=9 will be used if needed
                "wait_seconds": 1.0
            }
            
            kill_result = await client.call_tool("ssh_task_kill", kill_params)
            logger.info(f"task_kill result: {kill_result}")
            
            # Verify task_kill result
            kill_json = json.loads(extract_result_text(kill_result))
            assert 'result' in kill_json, "Result should include result status"
            # Possible results: 'terminated', 'killed', 'not_found', 'error'
            assert kill_json['result'] in ['terminated', 'killed'], f"Kill result unexpected: {kill_json['result']}"
            
            # Check status again to confirm it's not running
            time.sleep(1)  # Give it a moment to process the kill
            status_result_after_kill = await client.call_tool("ssh_task_status", status_params)
            status_json_after_kill = json.loads(extract_result_text(status_result_after_kill))
            assert status_json_after_kill['status'] != 'running', "Task should not be running after kill"
            
            # Clean up files created by the task
            logger.info("Cleaning up task output files")
            await client.call_tool("ssh_cmd_run", {
                "command": "rm -f /tmp/task_output.txt /tmp/task_stdout.log /tmp/task_stderr.log",
                "io_timeout": 5.0
            })
            
            logger.info("SSH task management test completed successfully")
        except Exception as e:
            logger.error(f"Error in SSH task management test: {e}", exc_info=True)
            raise
        finally:
            logger.info("Ensuring SSH connection is closed after task management test")
            await disconnect_ssh(client)
    
    print_test_footer()





@pytest.mark.asyncio
async def test_ssh_task_with_output(mcp_test_environment):
    """Test launching a task that produces output and verify that output."""
    print_test_header("Testing task with output")
    logger.info("Starting SSH task with output test")
        
    async with Client(mcp) as client:
        try:
            # Ensure we have a connection
            assert await make_connection(client), "Failed to establish SSH connection"
            logger.info("SSH connection established for task with output test")
            
            # Create a script that generates output
            script_content = """#!/bin/bash
for i in {1..3}; do
    echo "Line $i of output"
    sleep 0.5 # Reduced sleep for faster test
done
echo "Task completed successfully"
"""
            
            script_path = "/tmp/test_script.sh"
            output_log_path = "/tmp/script_output.log"
            error_log_path = "/tmp/script_error.log"

            # Create the script file using ssh_run
            logger.info(f"Creating test script: {script_path}")
            # Use cat with a heredoc to write the script content
            # Ensure the heredoc marker 'EOF' is not indented
            create_script_command = f"""
cat > {script_path} << 'EOF'
{script_content}
EOF
chmod +x {script_path}
"""
            await client.call_tool("ssh_cmd_run", {
                "command": create_script_command,
                "io_timeout": 10.0 # Increased timeout for script creation
            })
            
            # Launch the script as a background task
            logger.info(f"Launching script {script_path} as a background task")
            launch_params = {
                "command": script_path,
                "stdout_log": output_log_path,
                "stderr_log": error_log_path,
                "log_output": True
            }
            
            launch_result = await client.call_tool("ssh_task_launch", launch_params)
            launch_json = json.loads(extract_result_text(launch_result))
            pid = launch_json['pid']
            logger.info(f"Launched task with PID: {pid}")
            
            # Wait for the script to complete (it takes about 1.5 seconds + overhead)
            logger.info("Waiting for script to complete...")
            max_wait_time = 10  # seconds
            poll_interval = 0.5 # seconds
            elapsed_time = 0
            task_completed = False
            while elapsed_time < max_wait_time:
                status_result = await client.call_tool("ssh_task_status", {"pid": pid})
                status_json = json.loads(extract_result_text(status_result))
                if status_json['status'] != 'running':
                    logger.info(f"Task completed with status: {status_json['status']}")
                    task_completed = True
                    break
                time.sleep(poll_interval)
                elapsed_time += poll_interval
            
            assert task_completed, f"Task did not complete within {max_wait_time} seconds."
            
            # Check the output file
            logger.info(f"Reading output log: {output_log_path}")
            cat_result = await client.call_tool("ssh_cmd_run", {
                "command": f"cat {output_log_path}",
                "io_timeout": 5.0
            })
            
            cat_json = json.loads(extract_result_text(cat_result))
            script_output = cat_json['output']
            logger.info(f"Script output: {script_output}")
            
            # Verify the output contains expected lines
            assert "Line 1 of output" in script_output, "Expected output line 1 not found"
            assert "Line 3 of output" in script_output, "Expected output line 3 not found"
            assert "Task completed successfully" in script_output, "Task completion message not found"
            
            # Clean up script and log files
            logger.info("Cleaning up script and output files")
            cleanup_command = f"rm -f {script_path} {output_log_path} {error_log_path}"
            await client.call_tool("ssh_cmd_run", {
                "command": cleanup_command,
                "io_timeout": 5.0
            })
            
            logger.info("SSH task with output test completed successfully")
        except Exception as e:
            logger.error(f"Error in SSH task with output test: {e}", exc_info=True)
            raise
        finally:
            logger.info("Ensuring SSH connection is closed after task with output test")
            await disconnect_ssh(client)
    
    print_test_footer()


@pytest.mark.asyncio
async def test_ssh_task_kill_force_kill_used_reflects_actual_need(mcp_test_environment):
    """Test that force_kill_used reflects whether the SIGKILL fallback was actually
    NEEDED, not just whether force=True was PASSED. Regression test: before this
    fix, kill_task echoed back whatever `force` the caller passed as
    `force_kill_used`, so a caller could never tell a clean SIGTERM kill from one
    that needed the SIGKILL fallback. `sleep` doesn't trap SIGTERM (default action
    is to terminate), so a plain SIGTERM should always be enough here - even with
    force=True passed (asking the tool to fall back to SIGKILL if needed),
    force_kill_used must come back False since the fallback was never actually used.
    """
    print_test_header("Testing ssh_task_kill's force_kill_used reflects actual need, not just the force param")
    logger.info("Starting force_kill_used accuracy regression test")

    async with Client(mcp) as client:
        try:
            assert await make_connection(client), "Failed to establish SSH connection"

            launch_result = await client.call_tool("ssh_task_launch", {
                "command": "sleep 30"
            })
            launch_json = json.loads(extract_result_text(launch_result))
            pid = launch_json['pid']
            logger.info(f"Launched easily-killable task with PID: {pid}")

            time.sleep(0.5)

            kill_result = await client.call_tool("ssh_task_kill", {
                "pid": pid,
                "signal": 15,
                "force": True,
                "wait_seconds": 1.0
            })
            kill_json = json.loads(extract_result_text(kill_result))
            logger.info(f"task_kill result: {kill_json}")

            assert kill_json['result'] == 'killed', f"Unexpected kill result: {kill_json}"
            assert kill_json['force_kill_used'] is False, (
                f"Expected force_kill_used=False since plain SIGTERM was enough to "
                f"kill a plain 'sleep' process - got {kill_json['force_kill_used']!r} "
                f"(this is the exact bug: force_kill_used used to just echo back "
                f"force=True regardless of whether SIGKILL was actually needed)"
            )

            logger.info("force_kill_used correctly reflected that SIGKILL was never needed")
        except Exception as e:
            logger.error(f"Error in force_kill_used accuracy test: {e}", exc_info=True)
            raise
        finally:
            await disconnect_ssh(client)
            logger.info("SSH connection for force_kill_used accuracy test cleaned up")

    print_test_footer()


@pytest.mark.asyncio
async def test_task_not_in_history(mcp_test_environment):
    """Test that background tasks don't appear in command history."""
    print_test_header("Testing task not appearing in command history")
    logger.info("Starting test to verify tasks don't appear in command history")

    async with Client(mcp) as client:
        try:
            # Ensure connection is established
            assert await make_connection(client), "Failed to establish SSH connection"
            logger.info("SSH connection established for task history test")

            # Get initial command history
            history_before = await client.call_tool("ssh_cmd_history", {})
            # Handle case where history might be empty
            result_text = extract_result_text(history_before)
            if result_text:
                history_before_json = json.loads(result_text)
                # Handle case where limit=1 returns a single dict instead of a list
                if isinstance(history_before_json, dict):
                    history_before_json = [history_before_json]
                initial_history_count = len(history_before_json)
            else:
                history_before_json = []
                initial_history_count = 0
            logger.info(f"Initial command history count: {initial_history_count}")

            # Launch a background task
            task_cmd = "sleep 5"
            task_result = await client.call_tool("ssh_task_launch", {
                "command": task_cmd
            })
            task_json = json.loads(extract_result_text(task_result))
            task_pid = task_json.get('pid')
            logger.info(f"Launched task with PID: {task_pid}")

            # Wait a moment to ensure any history updates would have occurred
            time.sleep(1)

            # Get command history after launching task
            history_after = await client.call_tool("ssh_cmd_history", {})
            # Handle case where history might be empty
            result_text = extract_result_text(history_after)
            if result_text:
                history_after_json = json.loads(result_text)
                # Handle case where limit=1 returns a single dict instead of a list
                if isinstance(history_after_json, dict):
                    history_after_json = [history_after_json]
                after_history_count = len(history_after_json)
            else:
                history_after_json = []
                after_history_count = 0
            logger.info(f"Command history count after task launch: {after_history_count}")

            # Verify task command is not in history
            assert after_history_count == initial_history_count, "Task should not appear in command history"

            # Run a regular command to verify history still works
            run_result = await client.call_tool("ssh_cmd_run", {
                "command": "echo 'This is a regular command'"
            })

            # Get history again
            history_final = await client.call_tool("ssh_cmd_history", {})
            # Handle case where history might be empty
            result_text = extract_result_text(history_final)
            if result_text:
                history_final_json = json.loads(result_text)
                # Handle case where limit=1 returns a single dict instead of a list
                if isinstance(history_final_json, dict):
                    history_final_json = [history_final_json]
                final_history_count = len(history_final_json)
            else:
                history_final_json = []
                final_history_count = 0
            logger.info(f"Final command history count: {final_history_count}")

            # Verify regular command appears in history
            assert final_history_count == initial_history_count + 1, "Regular command should appear in history"

            # Wait for task to complete
            time.sleep(5)

            logger.info("Task history test completed successfully")
        except Exception as e:
            logger.error(f"Error in task history test: {e}")
            raise
        finally:
            await disconnect_ssh(client)
            logger.info("SSH connection for task history test cleaned up")

    print_test_footer()


@pytest.mark.asyncio
async def test_task_status_wait_seconds_returns_when_task_exits(mcp_test_environment):
    """ssh_task_status(wait_seconds=N) waits for the process to exit and returns early
    (1.7.1): the way to wait for a task without running `sleep` on the host."""
    async with Client(mcp) as client:
        assert await make_connection(client), "Failed to establish SSH connection"
        launched = json.loads(extract_result_text(
            await client.call_tool("ssh_task_launch", {"command": "sleep 4"})))
        pid = launched['pid']
        pids = [pid]
        try:
            # No wait: answers at once, still running, no waited_seconds field.
            now = json.loads(extract_result_text(await client.call_tool("ssh_task_status", {"pid": pid})))
            assert now['running'] is True and 'waited_seconds' not in now, now

            started = time.monotonic()
            done = json.loads(extract_result_text(
                await client.call_tool("ssh_task_status", {"pid": pid, "wait_seconds": 40})))
            elapsed = time.monotonic() - started
            assert done['status'] == 'exited' and done['running'] is False, done
            assert elapsed < 25, f"should return when the task exits, not after the full wait ({elapsed:.1f}s)"
            assert 0 < done['waited_seconds'] <= elapsed + 1, done

            # A wait that runs out: still running, waited about that long.
            launched = json.loads(extract_result_text(
                await client.call_tool("ssh_task_launch", {"command": "sleep 30"})))
            pid2 = launched['pid']
            pids.append(pid2)
            still = json.loads(extract_result_text(
                await client.call_tool("ssh_task_status", {"pid": pid2, "wait_seconds": 3})))
            assert still['running'] is True and 2.5 <= still['waited_seconds'] <= 10, still
            await client.call_tool("ssh_task_kill", {"pid": pid2})
        finally:
            logs = " ".join(f"/tmp/task-{p}.log" for p in pids)
            await client.call_tool("ssh_cmd_run", {"command": f"rm -f {logs}"})

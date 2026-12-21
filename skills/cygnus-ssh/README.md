# cygnus-ssh skill

An Agent Skill (a `SKILL.md` folder) that teaches an AI agent to use the
cygnus-ssh-mcp server well: which of its 46 tools to use when, how the command
timeouts and polling work, how to edit config files safely, what to do when a
host's SSH key changes, and how Linux, macOS, Windows, BusyBox, BSD and no-SFTP
hosts differ.

The MCP server provides the tools. This skill provides the know-how. It's
optional, but agents that have it make fewer wrong turns: rerunning a command
that timed out but is still running, `cd` in one call and expecting it in the
next, PowerShell syntax under Windows' `cmd.exe`, reading the host config file.

## Requirements

- The cygnus-ssh-mcp server (the `cygnus-ssh-mcp` package on PyPI), **version 2.0 or
  later**, installed and added to your MCP client - see the project README. For a 1.x
  server use the skill from the 1.7.1 release: this one names a `host` on every call,
  which 1.x tools don't accept.
- An agent that supports `SKILL.md` skills (Claude Code, Claude Desktop /
  claude.ai, and other agents that read the Agent Skills format).

## Install

Each release ships `cygnus-ssh-skill-<version>.zip`, which unpacks to a
`cygnus-ssh/` folder with `SKILL.md` directly inside it. (In the source tree the
same folder is `skills/cygnus-ssh/`.)

**Claude Code** - copy the folder into your skills directory:

```bash
# for all your projects
cp -r cygnus-ssh ~/.claude/skills/

# or for one project only
cp -r cygnus-ssh <your-project>/.claude/skills/
```

**Claude Desktop / claude.ai** - upload the release zip as it is under
Settings -> Capabilities -> Skills.

**Other agents** - put the `cygnus-ssh` folder wherever your agent loads
skills from.

## Contents

```text
cygnus-ssh/
  SKILL.md                         core rules and tool-selection guide
  references/
    command-execution.md           timeouts, polling, output, tasks, killing
    files-and-transfers.md         reading, line edits, writes, transfers, archives
    platforms.md                   Linux / macOS / Windows / BusyBox / BSD / no-SFTP
    troubleshooting.md             symptom -> cause -> fix
```

The agent loads `SKILL.md` when a task involves SSH work, and opens a reference
file only when it needs it.

## License

GPL-3.0, same as cygnus-ssh-mcp.

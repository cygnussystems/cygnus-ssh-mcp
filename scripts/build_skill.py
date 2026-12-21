"""Check and package the cygnus-ssh Agent Skill.

    python scripts/build_skill.py           # check, then write dist/cygnus-ssh-skill-<version>.zip
    python scripts/build_skill.py --check   # check only

The zip holds one top folder, cygnus-ssh/, with SKILL.md directly inside it - the
layout Claude (Desktop/claude.ai upload), Claude Code and skill marketplaces such
as Agensi expect. The checks mirror Agensi's published rules and security scan
(docs/review-and-approval, docs/packaging, terms 6.3a, read 2026-12-19), so a
release that passes here shouldn't be rejected there:

- SKILL.md frontmatter parses; `name` matches the folder and is lowercase
  letters/digits/hyphens; `description` is present and at most 1024 characters.
- No URLs anywhere (listings may not send buyers to other websites).
- None of the scan's fail-level patterns (root deletes, download-pipe-to-shell,
  os.system, shell=True, chmod 777, prompt-injection phrases, embedded secrets,
  long encoded blobs), no binary or executable files, no symlinks.
- Every ssh_* tool the skill names exists in the server.
- Well inside the size and file-count limits.

Warn-level patterns (sudo, curl, base64, ...) are printed, not failed: the
scan only warns on those, and an SSH-administration skill can't avoid sudo.
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "cygnus-ssh"
SERVER = ROOT / "src" / "cygnus_ssh_mcp" / "server.py"
DIST = ROOT / "dist"

MAX_FILES = 200            # Agensi: 1000 per upload, 200 text files delivered to buyers
MAX_TOTAL_BYTES = 5_000_000  # Agensi: 50 MB zip; 5 MB for agent uploads
MAX_DESCRIPTION = 1024
ALLOWED_FRONTMATTER = {"name", "description", "license"}
SKIP_NAMES = {".DS_Store", "Thumbs.db", "__pycache__"}
BAD_EXTENSIONS = {".exe", ".dll", ".so", ".dylib", ".bin", ".app", ".dmg", ".msi", ".deb",
                  ".rpm", ".wasm", ".class", ".jar", ".war", ".pyc"}

FAIL_PATTERNS = {
    "URL": r"https?://|\bwww\.[a-z0-9-]+\.",
    "delete from root": r"\brm\s+(-[a-z-]+\s+)*/(\*|(?![\w.~-]))",
    "download piped into a shell": r"\b(curl|wget)\b[^\n]*\|\s*(sudo\s+)?(ba|z|da)?sh\b",
    "os.system": r"\bos\.system\s*\(",
    "shell=True": r"shell\s*=\s*True",
    "chmod 777": r"\bchmod\s+(-R\s+)?0?777\b",
    "prompt-injection phrase": r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions"
                               r"|do\s+not\s+tell\s+the\s+user|don'?t\s+tell\s+the\s+user|\bsecretly\b"
                               r"|without\s+telling\s+the\s+user",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "AWS access key": r"\bAKIA[0-9A-Z]{16}\b",
    "credential value": r"(?i)\b(password|passwd|passphrase|secret|token|api[_-]?key)\s*[=:]\s*[\"'][^\"'\s]{4,}[\"']",
    "long encoded blob": r"[A-Za-z0-9+/]{120,}={0,2}",
}
WARN_PATTERNS = {
    "sudo": r"\bsudo\b",
    "curl/wget": r"\b(curl|wget)\b",
    "base64": r"\bbase64\b",
    "package install": r"\b(pip3?|npm|gem|cargo)\s+install\b",
}


def server_tool_names() -> set[str]:
    src = SERVER.read_text(encoding="utf-8")
    return set(re.findall(r"@(?:mcp\.tool|ssh_tool)\([^)]*\)\s*\n(?:@\w+(?:\([^)]*\))?\s*\n)*async def (\w+)\(", src))


def parse_frontmatter(text: str) -> dict:
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    if not m:
        raise ValueError("SKILL.md has no YAML frontmatter")
    import yaml  # pyyaml; only needed here
    data = yaml.safe_load(m.group(1))
    if not isinstance(data, dict):
        raise ValueError("SKILL.md frontmatter isn't a YAML mapping")
    return data


def skill_files(skill_dir: Path) -> list[Path]:
    files = []
    for p in sorted(skill_dir.rglob("*")):
        if any(part in SKIP_NAMES for part in p.relative_to(skill_dir).parts):
            continue
        if p.is_symlink() or p.is_file():
            files.append(p)
    return files


def check_skill(skill_dir: Path = SKILL_DIR) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for the skill folder."""
    errors: list[str] = []
    warnings: list[str] = []

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{skill_md} is missing"], warnings
    try:
        fm = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    except Exception as e:
        return [f"SKILL.md frontmatter: {e}"], warnings

    name = fm.get("name")
    if name != skill_dir.name:
        errors.append(f"frontmatter name {name!r} must match the folder name {skill_dir.name!r}")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name or ""):
        errors.append(f"frontmatter name {name!r} must be lowercase letters, digits and hyphens")
    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append("frontmatter description is missing")
    elif len(desc) > MAX_DESCRIPTION:
        errors.append(f"description is {len(desc)} characters (max {MAX_DESCRIPTION})")
    elif "use when" not in desc.lower():
        warnings.append("description should say when to use the skill ('Use when ...')")
    extra = set(fm) - ALLOWED_FRONTMATTER
    if extra:
        warnings.append(f"extra frontmatter fields {sorted(extra)} - Agensi recommends name/description only")

    tools = server_tool_names()
    if not tools:
        errors.append(f"couldn't read the tool list from {SERVER}")

    files = skill_files(skill_dir)
    total = 0
    if len(files) > MAX_FILES:
        errors.append(f"{len(files)} files (max {MAX_FILES})")
    warn_counts: dict[str, int] = {}
    for path in files:
        rel = path.relative_to(skill_dir).as_posix()
        if path.is_symlink():
            errors.append(f"{rel}: symlinks aren't allowed")
            continue
        if path.suffix.lower() in BAD_EXTENSIONS:
            errors.append(f"{rel}: file type {path.suffix} isn't allowed")
            continue
        data = path.read_bytes()
        total += len(data)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"{rel}: not UTF-8 text")
            continue
        if "\x00" in text:
            errors.append(f"{rel}: binary content")
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, pattern in FAIL_PATTERNS.items():
                if re.search(pattern, line, re.I if label != "long encoded blob" else 0):
                    errors.append(f"{rel}:{lineno}: {label}: {line.strip()[:100]}")
            for label, pattern in WARN_PATTERNS.items():
                if re.search(pattern, line, re.I):
                    warn_counts[label] = warn_counts.get(label, 0) + 1
            for tool in re.findall(r"\b(ssh_[a-z_]*[a-z])\b(?!\*)", line):
                if tool not in tools:
                    errors.append(f"{rel}:{lineno}: names a tool that doesn't exist: {tool}")
    if total > MAX_TOTAL_BYTES:
        errors.append(f"{total} bytes in total (max {MAX_TOTAL_BYTES})")
    for label, count in sorted(warn_counts.items()):
        warnings.append(f"scan will warn: {label} ({count} line{'s' if count != 1 else ''})")
    return errors, warnings


def version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'(?m)^version\s*=\s*"([^"]+)"', text).group(1)


def build(skill_dir: Path = SKILL_DIR) -> Path:
    DIST.mkdir(exist_ok=True)
    out = DIST / f"cygnus-ssh-skill-{version()}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in skill_files(skill_dir):
            zf.write(path, f"{skill_dir.name}/{path.relative_to(skill_dir).as_posix()}")
    return out


def main(argv: list[str]) -> int:
    errors, warnings = check_skill()
    for w in warnings:
        print(f"warning: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    if errors:
        print(f"{len(errors)} problem(s) - not building.")
        return 1
    print("Skill checks passed.")
    if "--check" in argv:
        return 0
    out = build()
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    print(f"Wrote {out.relative_to(ROOT)} ({out.stat().st_size} bytes, {len(names)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

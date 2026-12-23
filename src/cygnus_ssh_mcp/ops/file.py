import os
import ntpath
import posixpath
import re
import tempfile
import shlex
import logging
import time
import tarfile
import zipfile
from abc import ABC, abstractmethod
from typing import Optional, Callable, Dict, Any
from cygnus_ssh_mcp.models import SshError, CommandFailed, sftp_progress_callback
from cygnus_ssh_mcp.ps_encode import powershell_encoded_command


# =============================================================================
# Local Archive Utilities (for directory transfer)
# =============================================================================

def local_tree_stats(root: str) -> Dict[str, int]:
    """Regular files, subdirectories (not counting root itself) and total file bytes
    of a local directory tree - what a directory transfer actually carries."""
    files = directories = payload = 0
    for current, dirnames, filenames in os.walk(root):
        directories += len(dirnames)
        for name in filenames:
            path = os.path.join(current, name)
            if os.path.isfile(path) and not os.path.islink(path):
                files += 1
                payload += os.path.getsize(path)
    return {'files': files, 'directories': directories, 'payload_bytes': payload}


def archive_member_stats(archive_path: str, archive_format: str) -> Dict[str, Any]:
    """Regular files, subdirectories (not counting the archive's top-level folder) and
    total file bytes in an archive, plus the name of its single top-level folder (None
    if the archive doesn't have exactly one)."""
    entries = []  # (normalized path, is_dir, size)
    if archive_format == 'tar.gz':
        with tarfile.open(archive_path, 'r:gz') as tar:
            for m in tar.getmembers():
                if m.isreg() or m.isdir():
                    entries.append((m.name.replace('\\', '/').strip('/'), m.isdir(), m.size if m.isreg() else 0))
    elif archive_format == 'zip':
        with zipfile.ZipFile(archive_path, 'r') as zf:
            for info in zf.infolist():
                name = info.filename.replace('\\', '/')
                entries.append((name.strip('/'), name.endswith('/'), 0 if name.endswith('/') else info.file_size))
    else:
        raise SshError(f"Unsupported archive format: {archive_format}")

    tops = {path.split('/')[0] for path, _, _ in entries if path}
    top = tops.pop() if len(tops) == 1 else None
    directories = set()
    files = payload = 0
    for path, is_dir, size in entries:
        if not path:
            continue
        parts = path.split('/')
        # every ancestor folder, and the entry itself if it's a folder
        for i in range(1, len(parts) + (1 if is_dir else 0)):
            directories.add('/'.join(parts[:i]))
        if not is_dir:
            files += 1
            payload += size
    if top is not None:
        directories.discard(top)
    return {'files': files, 'directories': len(directories), 'payload_bytes': payload,
            'top_level': top}


def create_local_archive(source_dir: str, archive_format: str) -> str:
    """
    Create a local archive from a directory.

    Args:
        source_dir: Path to directory to archive (must exist)
        archive_format: 'tar.gz' or 'zip'

    Returns:
        Path to the created temporary archive file

    Raises:
        SshError: If source directory doesn't exist or archive creation fails
    """
    logger = logging.getLogger(__name__)

    if not os.path.isdir(source_dir):
        raise SshError(f"Source directory does not exist: {source_dir}")

    source_dir = os.path.abspath(source_dir)
    base_name = os.path.basename(source_dir)

    if archive_format == 'tar.gz':
        suffix = '.tar.gz'
    elif archive_format == 'zip':
        suffix = '.zip'
    else:
        raise SshError(f"Unsupported archive format: {archive_format}")

    # Create temp file for archive
    fd, archive_path = tempfile.mkstemp(suffix=suffix, prefix='ssh_dir_transfer_')
    os.close(fd)

    try:
        logger.info(f"Creating {archive_format} archive from {source_dir}")

        if archive_format == 'tar.gz':
            with tarfile.open(archive_path, 'w:gz') as tar:
                # Add directory contents with the base directory name as root
                tar.add(source_dir, arcname=base_name)
        else:  # zip
            with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                for root, dirs, files in os.walk(source_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.join(base_name, os.path.relpath(file_path, source_dir))
                        zf.write(file_path, arcname)
                    # Also add empty directories
                    for dir_name in dirs:
                        dir_path = os.path.join(root, dir_name)
                        arcname = os.path.join(base_name, os.path.relpath(dir_path, source_dir)) + '/'
                        # zipfile doesn't have a direct way to add empty dirs, but we can add them
                        # Empty dirs will be created when files inside them are extracted

        archive_size = os.path.getsize(archive_path)
        logger.info(f"Created archive: {archive_path} ({archive_size} bytes)")
        return archive_path

    except Exception as e:
        # Clean up on failure
        if os.path.exists(archive_path):
            os.unlink(archive_path)
        raise SshError(f"Failed to create archive: {e}") from e


class UnsafeArchive(SshError):
    """An archive member would land outside the extraction directory."""


def _safe_member_target(dest_real: str, name: str) -> str:
    """The local path an archive member extracts to, or UnsafeArchive if that's
    outside dest_real (already a realpath). Archives come from remote hosts, so a
    member name can't be trusted: '../x', '/etc/x', 'C:\\x' and the like are refused."""
    norm = name.replace('\\', '/')
    if norm.startswith('/') or re.match(r'^[A-Za-z]:', norm):
        raise UnsafeArchive(f"Refusing to extract archive: member {name!r} has an absolute path, "
                            f"which would land outside the destination")
    parts = [p for p in norm.split('/') if p not in ('', '.')]
    if '..' in parts:
        raise UnsafeArchive(f"Refusing to extract archive: member {name!r} uses '..' and would "
                            f"land outside the destination")
    target = os.path.realpath(os.path.join(dest_real, *parts)) if parts else dest_real
    if target != dest_real and os.path.commonpath([dest_real, target]) != dest_real:
        raise UnsafeArchive(f"Refusing to extract archive: member {name!r} resolves outside the "
                            f"destination (through a symlink?)")
    return target


def _check_tar_members(tar: tarfile.TarFile, dest_real: str) -> None:
    """Refuse the whole archive up front if any member, or any link's target, would
    land outside dest_real - nothing is written unless every member is safe."""
    for m in tar.getmembers():
        _safe_member_target(dest_real, m.name)
        if m.issym():
            link = m.linkname.replace('\\', '/')
            if link.startswith('/') or re.match(r'^[A-Za-z]:', link):
                raise UnsafeArchive(f"Refusing to extract archive: symlink {m.name!r} points to an "
                                    f"absolute path ({m.linkname!r}), outside the destination")
            # A relative symlink resolves from its own directory; '..' left after
            # normalising means it points above the archive root.
            parent = posixpath.dirname(m.name.replace('\\', '/'))
            _safe_member_target(dest_real, posixpath.normpath(posixpath.join(parent, link)))
        elif m.islnk():
            _safe_member_target(dest_real, m.linkname)
        elif not (m.isreg() or m.isdir()):
            raise UnsafeArchive(f"Refusing to extract archive: member {m.name!r} is a device or "
                                f"special file")


def extract_local_archive(archive_path: str, dest_dir: str, archive_format: str) -> Dict[str, Any]:
    """
    Extract an archive to a local directory.

    The archive comes from a remote host, so it's treated as untrusted: if any member
    (or any link's target) would land outside dest_dir, the whole archive is refused
    before anything is written (path traversal / "zip slip").

    Args:
        archive_path: Path to archive file
        dest_dir: Destination directory (will be created if it doesn't exist)
        archive_format: 'tar.gz' or 'zip'

    Returns:
        Dictionary with extraction info (files_extracted, dest_dir)

    Raises:
        SshError: If archive doesn't exist, is unsafe, or extraction fails
    """
    logger = logging.getLogger(__name__)

    if not os.path.isfile(archive_path):
        raise SshError(f"Archive file does not exist: {archive_path}")

    # Create destination if it doesn't exist
    os.makedirs(dest_dir, exist_ok=True)
    dest_real = os.path.realpath(dest_dir)

    try:
        logger.info(f"Extracting {archive_format} archive to {dest_dir}")
        files_extracted = 0

        if archive_format == 'tar.gz':
            with tarfile.open(archive_path, 'r:gz') as tar:
                _check_tar_members(tar, dest_real)
                if hasattr(tarfile, 'data_filter'):
                    # Python 3.10.12+/3.11.4+/3.12+: the stdlib's own safety filter on top.
                    tar.extractall(path=dest_dir, filter='data')
                else:
                    tar.extractall(path=dest_dir)
                files_extracted = len(tar.getnames())
        elif archive_format == 'zip':
            with zipfile.ZipFile(archive_path, 'r') as zf:
                members = zf.infolist()
                # Check every member before writing any. Windows-made zips may use
                # backslashes as separators; _safe_member_target treats them as '/'.
                targets = [(m, _safe_member_target(dest_real, m.filename)) for m in members]
                for member, target_path in targets:
                    if member.filename.replace('\\', '/').endswith('/'):
                        os.makedirs(target_path, exist_ok=True)
                        continue
                    parent_dir = os.path.dirname(target_path)
                    if parent_dir:
                        os.makedirs(parent_dir, exist_ok=True)
                    with zf.open(member) as source, open(target_path, 'wb') as target:
                        target.write(source.read())

                files_extracted = len(members)
        else:
            raise SshError(f"Unsupported archive format: {archive_format}")

        logger.info(f"Extracted {files_extracted} items to {dest_dir}")
        return {
            'success': True,
            'files_extracted': files_extracted,
            'dest_dir': dest_dir
        }

    except UnsafeArchive:
        raise
    except tarfile.TarError as e:
        if type(e).__name__.endswith(('OutsideDestinationError', 'AbsolutePathError',
                                      'AbsoluteLinkError', 'SpecialFileError')):
            raise UnsafeArchive(f"Refusing to extract archive: {e} (outside the destination)") from e
        raise SshError(f"Failed to extract archive: {e}") from e
    except Exception as e:
        raise SshError(f"Failed to extract archive: {e}") from e



def _restore_line_endings(original: str, edited: str) -> str:
    """The line-edit tools work on LF-normalized text; give an edited file back its own
    CRLF line endings if that's what it used. They used to write every edited file back
    as LF, silently converting a CRLF (Windows) file (found 2026-09-28)."""
    crlf = original.count('\r\n')
    if crlf and crlf * 2 >= original.count('\n'):
        return edited.replace('\r\n', '\n').replace('\n', '\r\n')
    return edited

class SshFileOperations(ABC):
    """Base class for file operations. Platform-specific commands are abstract methods."""

    def __init__(self, ssh_client):
        """
        Args:
            ssh_client: Reference to parent SSH client
        """
        self.ssh_client = ssh_client
        self.logger = logging.getLogger(f"{__name__}.SshFileOperations")

    # ==========================================================================
    # Abstract command methods - implemented by platform-specific subclasses
    # ==========================================================================

    @abstractmethod
    def _cmd_stat_permissions(self, path: str) -> str:
        """Return command to get file permissions, uid, and gid (space-separated: perms uid gid)."""
        pass
        
    def read_file(self, remote_path: str, encoding: str = 'utf-8',
                   max_size: int = 10 * 1024 * 1024) -> str:
        """
        Read file contents directly via SFTP.

        This method uses SFTP to read raw bytes from the remote file and decodes
        them on the client side. This completely bypasses any shell or console
        encoding issues (like Windows PowerShell's OEM code page problem).

        Args:
            remote_path: Path to the file to read
            encoding: Character encoding to use when decoding (default: utf-8)
            max_size: Maximum file size in bytes to read (default: 10MB).
                     Set to 0 for no limit.

        Returns:
            The file contents as a string

        Raises:
            SshError: If the file cannot be read or exceeds max_size
        """
        sftp = None
        try:
            self.logger.info(f"Reading file via SFTP: {remote_path}")
            sftp = self.ssh_client.open_sftp()

            # Check file size first if max_size is set
            if max_size > 0:
                stat = sftp.stat(remote_path)
                if stat.st_size > max_size:
                    raise SshError(
                        f"File size ({stat.st_size} bytes) exceeds maximum allowed "
                        f"({max_size} bytes). Use max_size=0 for no limit or increase the limit."
                    )

            # Read the file contents
            with sftp.open(remote_path, 'rb') as f:
                raw_bytes = f.read()

            # Decode the bytes to string
            try:
                content = raw_bytes.decode(encoding)
            except UnicodeDecodeError as e:
                self.logger.warning(f"Failed to decode with {encoding}, trying with errors='replace': {e}")
                content = raw_bytes.decode(encoding, errors='replace')

            self.logger.info(f"Read {len(raw_bytes)} bytes from {remote_path}")
            return content

        except FileNotFoundError:
            self.logger.error(f"File not found: {remote_path}")
            raise SshError(f"File not found: {remote_path}")
        except PermissionError as e:
            self.logger.error(f"Permission denied reading {remote_path}: {e}")
            raise SshError(f"Permission denied: {remote_path}")
        except SshError:
            raise
        except Exception as e:
            self.logger.error(f"SFTP read failed for {remote_path}: {e}", exc_info=True)
            raise SshError(f"SFTP read failed: {e}") from e
        finally:
            if sftp:
                sftp.close()

    def get(self, remote_path: str, local_path: str) -> None:
        """Download a file from remote to local."""
        sftp = None
        try:
            self.logger.info(f"Downloading {remote_path} to {local_path}")
            sftp = self.ssh_client.open_sftp()
            # Into a temporary file beside the target, renamed over it only when the whole
            # download succeeded. sftp.get opens (and so empties) the local file before it
            # opens the remote one: a missing remote file used to leave an existing local
            # file at 0 bytes (found 2026-12-22).
            partial_path = f"{local_path}.{os.getpid()}.{int(time.time() * 1000)}.part"
            try:
                sftp.get(remote_path, partial_path, callback=sftp_progress_callback)
                os.replace(partial_path, local_path)
            finally:
                if os.path.exists(partial_path):
                    try:
                        os.remove(partial_path)
                    except OSError:
                        pass
            self.logger.info("Download complete.")
        except Exception as e:
            self.logger.error(f"SFTP get failed for {remote_path}: {e}", exc_info=True)
            raise SshError(f"SFTP get failed: {e}") from e
        finally:
            if sftp:
                sftp.close()

    def put(self, local_path: str, remote_path: str) -> None:
        """Upload a file from local to remote."""
        sftp = None
        try:
            self.logger.info(f"Uploading {local_path} to {remote_path}")
            sftp = self.ssh_client.open_sftp()
            sftp.put(local_path, remote_path, callback=sftp_progress_callback)
            self.logger.info("Upload complete.")
        except Exception as e:
            self.logger.error(f"SFTP put failed for {local_path} to {remote_path}: {e}", exc_info=True)
            raise SshError(f"SFTP put failed: {e}") from e
        finally:
            if sftp: 
                sftp.close()

    def mkdir(self, path: str, sudo: bool = False, mode: int = 0o755) -> None:
        """Create a remote directory with optional sudo."""
        self.logger.info(f"Creating directory {path} (sudo={sudo}, mode={mode:o})")
        if sudo:
            self.ssh_client.run(f"mkdir -p -m {mode:o} {shlex.quote(path)}", sudo=True)
        else:
            with self.ssh_client.open_sftp() as sftp:
                sftp.mkdir(path, mode)

    def rmdir(self, path: str, sudo: bool = False, recursive: bool = False) -> None:
        """Remove a remote directory with optional sudo."""
        self.logger.info(f"Removing directory {path} (sudo={sudo}, recursive={recursive})")
        if recursive:
            cmd = f"rm -rf {shlex.quote(path)}"
        else:
            cmd = f"rmdir {shlex.quote(path)}"
        self.ssh_client.run(cmd, sudo=sudo)

    def listdir(self, path: str) -> list:
        """List contents of a remote directory."""
        self.logger.info(f"Listing directory {path}")
        with self.ssh_client.open_sftp() as sftp:
            return sftp.listdir(path)

    def stat(self, path: str) -> dict:
        """Get file/directory status info."""
        self.logger.debug(f"Getting stats for {path}")
        with self.ssh_client.open_sftp() as sftp:
            return sftp.stat(path)

    def find_lines_with_pattern(self, remote_file: str, pattern: str, 
                               regex: bool = False, sudo: bool = False) -> dict:
        """
        Search for a pattern in a remote file and return matching lines.
        
        Args:
            remote_file: Path to remote file
            pattern: Text or regex pattern to search for
            regex: Whether to treat pattern as a regular expression. If True, uses grep -E.
                   Note: For portability with `grep -E`, avoid PCRE-specific syntax like '`\\d`'.
                   Use POSIX ERE compatible patterns (e.g., `[0-9]` or `[[:digit:]]` for digits).
            sudo: Whether to use sudo for the operation
            
        Returns:
            Dictionary with total matches and list of matches (line number and content).
            If no matches are found, 'total_matches' is 0 and 'matches' is an empty list.
            If an error occurs (e.g., file not found, permission issues), an 'error' key will be present.
        """
        self.logger.info(f"Searching for pattern '{pattern}' in {remote_file} (regex={regex}, sudo={sudo})")
        
        grep_option = "-E" if regex else "-F" # -F for fixed string (literal), -E for extended regex
        
        # Use shlex.quote for the pattern to handle special characters safely for the shell.
        # The '--' argument signifies the end of options, so patterns starting with '-' are not misinterpreted by grep.
        cmd = f"grep {grep_option} -n -- {shlex.quote(pattern)} {shlex.quote(remote_file)}"
        
        try:
            handle = self.ssh_client.run(cmd, sudo=sudo)
            # If exit_code is 0, grep found matches.
            output_str = handle.get_full_output() # This is a string
            
            matches = []
            # Ensure output_str is not None before splitting. If output_str is empty, splitlines() is empty list.
            for line in (output_str or "").splitlines(): 
                if ":" in line: # Expect "line_number:content"
                    parts = line.split(":", 1)
                    if len(parts) == 2:
                        line_num_str, content = parts
                        try:
                            line_num = int(line_num_str)
                            matches.append({"line_number": line_num, "content": content})
                        except ValueError:
                            self.logger.warning(f"Could not parse line number from grep output line: '{line}'")
                    else: 
                        self.logger.warning(f"Unexpected grep output format (malformed split): '{line}'")
            
            return {
                "total_matches": len(matches),
                "matches": matches
            }
        except CommandFailed as e:
            if e.exit_code == 1: # grep returns 1 if no lines were selected (not an error for this function's purpose)
                self.logger.info(f"No matches found in {remote_file} for pattern '{pattern}' (grep exit code 1).")
                return {"total_matches": 0, "matches": []}
            else: # Other exit codes (>=2) indicate an error with grep execution (e.g., file not found, permissions).
                stderr_info = f" Stderr: {e.stderr.strip()}" if hasattr(e, 'stderr') and e.stderr else ""
                error_message = f"grep command failed with exit code {e.exit_code} while searching {remote_file}.{stderr_info}"
                self.logger.error(f"{error_message} (Full exception details: {e})")
                
                # Check for common file-related issues in stderr, which grep might report with exit code 2
                if hasattr(e, 'stderr') and e.stderr: # Ensure stderr exists and is not empty
                    if "No such file or directory" in e.stderr:
                        return {"total_matches": 0, "matches": [], "error": f"File not found: {remote_file}"}
                    if "Permission denied" in e.stderr:
                        err_msg = f"Permission denied for {remote_file}"
                        if not sudo: err_msg += ". Try with sudo=True"
                        return {"total_matches": 0, "matches": [], "error": err_msg}
                
                return {"total_matches": 0, "matches": [], "error": error_message}
        except SshError as e: # Catch other SshErrors (e.g. connection problems, timeouts not caught by run)
            self.logger.error(f"SshError during find_lines_with_pattern for {remote_file}: {e}", exc_info=True)
            # Attempt to provide a more specific common error message based on string content
            str_e = str(e).lower()
            if "no such file or directory" in str_e:
                return {"total_matches": 0, "matches": [], "error": f"File not found: {remote_file}"}
            if "permission denied" in str_e:
                err_msg = f"Permission denied for {remote_file}"
                if not sudo: err_msg += ". Try with sudo=True"
                return {"total_matches": 0, "matches": [], "error": err_msg}
            return {"total_matches": 0, "matches": [], "error": f"SSH operation failed: {str(e)}"}
        except Exception as e: # Catch any other unexpected errors
            self.logger.error(f"Unexpected error in find_lines_with_pattern for {remote_file}: {e}", exc_info=True)
            return {"total_matches": 0, "matches": [], "error": f"An unexpected error occurred: {str(e)}"}

    def get_context_around_line(self, remote_file: str, match_line: str, 
                               context: int = 3, sudo: bool = False) -> dict:
        """
        Get lines before and after a line that matches exactly.
        
        Args:
            remote_file: Path to remote file
            match_line: Exact line content to match
            context: Number of lines before and after to include
            sudo: Whether to use sudo for the operation
            
        Returns:
            Dictionary with match line number and context block
        """
        self.logger.info(f"Getting context around line in {remote_file} (context={context}, sudo={sudo})")
        
        # First find the exact line number
        find_result = self.find_lines_with_pattern(remote_file, match_line, regex=False, sudo=sudo)
        
        if 'error' in find_result: # Propagate error from find_lines_with_pattern
            return {"match_found": False, "error": find_result['error']}

        if find_result["total_matches"] == 0:
            return {"match_found": False, "error": "Match line not found in file"}
        
        if find_result["total_matches"] > 1:
            return {"match_found": False, "error": "Multiple matches found for the line", "matches": find_result["matches"]}
        
        # Get the line number of the match
        match_line_number = find_result["matches"][0]["line_number"]
        
        # Calculate the range of lines to extract
        start_line = max(1, match_line_number - context)
        end_line = match_line_number + context
        
        # Use sed to extract the range of lines
        cmd = f"sed -n '{start_line},{end_line}p' {shlex.quote(remote_file)}"
        
        try:
            handle = self.ssh_client.run(cmd, sudo=sudo)
            output = handle.get_full_output()
            
            # Build the context block with line numbers
            context_block = []
            current_line = start_line
            for line_content in output.splitlines(): # Renamed 'line' to 'line_content' to avoid conflict
                context_block.append({"line_number": current_line, "content": line_content})
                current_line += 1
            
            return {
                "match_found": True,
                "match_line_number": match_line_number,
                "context_block": context_block
            }
        except CommandFailed as e: # Handle sed command failure
            stderr_info = f" Stderr: {e.stderr.strip()}" if hasattr(e, 'stderr') and e.stderr else ""
            error_message = f"sed command failed with exit code {e.exit_code}.{stderr_info}"
            self.logger.error(f"Error getting context from {remote_file}: {error_message} (Full exception: {e})")
            return {"match_found": False, "error": error_message}
        except Exception as e: # General errors
            self.logger.error(f"Error getting context around line in {remote_file}: {e}", exc_info=True)
            return {"match_found": False, "error": str(e)}

    def _read_text_for_edit(self, remote_file: str, sudo: bool, parent_tool: Optional[str] = None) -> str:
        """Current text of a file about to be edited: over SFTP as the connected user, or -
        if that's denied and sudo was requested (Linux/macOS) - with 'sudo cat'. Raises
        SshError with a clear message if the content can't be read either way."""
        try:
            with self.ssh_client.open_sftp() as sftp:
                with sftp.file(remote_file, 'r') as f:
                    return f.read().decode('utf-8', errors='replace')
        except Exception as e:
            first_error = e
        if not sudo or self.ssh_client.os_type == 'windows':
            raise SshError(f"Cannot read {remote_file}: {first_error}. Nothing was changed."
                           + ("" if sudo else " If only root can read it, pass use_sudo=true."))
        try:
            handle = self.ssh_client.run(f"cat {shlex.quote(remote_file)}", sudo=True, io_timeout=30,
                                         origin='tool_internal', parent_tool=parent_tool)
        except Exception as e:
            raise SshError(f"Cannot read {remote_file}, even with sudo: {e}. Nothing was changed.") from e
        if handle.truncated:
            raise SshError(f"{remote_file} is too large to edit this way. Nothing was changed.")
        return handle.get_full_output()

    def replace_line_by_content(self, remote_file: str, match_line: str, new_lines: list,
                               sudo: bool = False, force: bool = False,
                               parent_tool: str = 'ssh_file_replace_line') -> dict:
        """
        Replace a unique line (by exact content, ignoring leading/trailing whitespace) with new lines.
        parent_tool: name of the calling MCP tool (ssh_file_replace_line or
        ssh_file_replace_line_multi both call this) - for history labeling of the
        sudo helper commands this may issue.
        """
        self.logger.info(f"Replacing line by content in {remote_file} (sudo={sudo}, force={force})")
        
        normalized_match_line = match_line.strip()

        if isinstance(new_lines, str):
            new_lines = [new_lines]
        
        try:
            with self.ssh_client.open_sftp() as sftp:
                sftp.stat(remote_file)
        except FileNotFoundError:
            return {"success": False, "error": f"File not found: {remote_file}"}
        except Exception as e:
            if not sudo or not force: # If not sudo, or sudo but not force, this is an error
                return {"success": False, "error": f"Error accessing file {remote_file}: {str(e)}"}
            self.logger.warning(f"Initial stat failed for {remote_file} but sudo and force are set: {e}")


        # Read the current content - with sudo when the user can't read it and use_sudo is
        # set. If it can't be read at all, fail: never report "success / no changes needed"
        # without having seen the file (it used to, with force=True: the edit was applied
        # to empty text, found nothing, and returned success - 2026-09-28).
        try:
            content = self._read_text_for_edit(remote_file, sudo, parent_tool)
        except SshError as e:
            return {"success": False, "error": str(e)}
        can_check_duplicates = True

        if can_check_duplicates and content is not None:
            file_lines = content.splitlines()
            match_count = 0
            matched_indices = []
            for idx, line_content_iter in enumerate(file_lines): # Renamed line_content to avoid conflict
                stripped_line_content = line_content_iter.strip()
                if stripped_line_content == normalized_match_line:
                    match_count += 1
                    matched_indices.append(idx)
            
            if match_count == 0:
                self.logger.error(f"Match line not found in file (normalized): '{normalized_match_line}' (original: '{match_line}')")
                return {"success": False, "error": f"Match line not found in file: {match_line}"}
            if match_count > 1:
                self.logger.error(f"Match line is not unique in file (found {match_count} occurrences at indices {matched_indices} for normalized: '{normalized_match_line}') (original: '{match_line}')")
                return {"success": False, "error": f"Match line is not unique in file (found {match_count} occurrences): {match_line}"}
        elif not can_check_duplicates and sudo and force:
             self.logger.warning(f"Proceeding with replace operation on {remote_file} without duplicate check due to sudo and force flags and read failure.")
        elif content is None and not (sudo and force): 
            return {"success": False, "error": "Internal error: Content is None without sudo and force."}


        def modify_func(text):
            text_normalized = text.replace('\r\n', '\n')
            lines = text_normalized.splitlines(keepends=True)
            modified = False
            result = []
            
            for line_iter in lines: # Renamed line to avoid conflict
                if line_iter.strip() == normalized_match_line and not modified: 
                    for new_line_content in new_lines:
                        result.append(new_line_content + '\n') 
                    modified = True
                else:
                    result.append(line_iter) 
            
            return _restore_line_endings(text, "".join(result)) if modified else text_normalized

        # On Windows, sudo is not applicable - use the non-sudo path
        is_windows = self.ssh_client.os_type == 'windows'
        if sudo and not is_windows:
            remote_temp_path = f"/tmp/replace_line_{posixpath.basename(remote_file)}_{int(time.time())}"
            try:
                op_result = self._replace_content_sudo(remote_file, remote_temp_path, modify_func,
                                                       sudo=sudo, force=force,
                                                       original_content_for_check=content if can_check_duplicates else None,
                                                       parent_tool=parent_tool)
                if isinstance(op_result, dict) and not op_result.get("success", False):
                    return op_result
                if op_result.get("message") == "No changes needed":
                     return {"success": True, "message": "No changes needed (match line not found or content identical)."}
                return {"success": True, "lines_written": len(new_lines)}
            except Exception as e:
                self.logger.error(f"Failed to replace line in {remote_file}: {e}", exc_info=True)
                return {"success": False, "error": str(e)}
        else: 
            if force: self.logger.warning("force=True has no effect when sudo=False for replace_line_by_content")
            if content is None: 
                 return {"success": False, "error": "Internal error: content is None for non-sudo operation."}
            try:
                modified_content = modify_func(content) 
                if modified_content != content.replace('\r\n', '\n'): 
                    local_temp_fd, local_temp_path = tempfile.mkstemp(text=True)
                    try:
                        with os.fdopen(local_temp_fd, 'w', encoding='utf-8', newline='\n') as f: 
                            f.write(modified_content)
                        self.logger.info(f"Content modified for {remote_file}. Uploading changes.")
                        self.put(local_temp_path, remote_file)
                        return {"success": True, "lines_written": len(new_lines)}
                    finally:
                        if os.path.exists(local_temp_path): os.unlink(local_temp_path)
                else: 
                    return {"success": True, "message": "No changes needed (match line not found or content identical)."}
            except Exception as e:
                self.logger.error(f"Failed to replace line in {remote_file}: {e}", exc_info=True)
                return {"success": False, "error": str(e)}

    def insert_lines_after_match(self, remote_file: str, match_line: str, lines_to_insert: list,
                                sudo: bool = False, force: bool = False,
                                parent_tool: str = 'ssh_file_insert_lines_after_match') -> dict:
        """
        Insert lines after a unique line match (ignoring leading/trailing whitespace).
        """
        self.logger.info(f"Inserting lines after match in {remote_file} (sudo={sudo}, force={force})")

        normalized_match_line = match_line.strip()

        if isinstance(lines_to_insert, str):
            lines_to_insert = [lines_to_insert]
        
        try:
            with self.ssh_client.open_sftp() as sftp:
                sftp.stat(remote_file)
        except FileNotFoundError:
            return {"success": False, "error": f"File not found: {remote_file}"}
        except Exception as e:
            if not sudo or not force:
                return {"success": False, "error": f"Error accessing file {remote_file}: {str(e)}"}
            self.logger.warning(f"Initial stat failed for {remote_file} but sudo and force are set: {e}")

        # Read the current content - with sudo when the user can't read it and use_sudo is
        # set. If it can't be read at all, fail: never report "success / no changes needed"
        # without having seen the file (it used to, with force=True: the edit was applied
        # to empty text, found nothing, and returned success - 2026-09-28).
        try:
            content = self._read_text_for_edit(remote_file, sudo, parent_tool)
        except SshError as e:
            return {"success": False, "error": str(e)}
        can_check_duplicates = True
        
        if can_check_duplicates and content is not None:
            file_lines = content.splitlines()
            match_count = 0
            matched_indices = []
            for idx, line_content_iter in enumerate(file_lines): # Renamed line_content to avoid conflict
                stripped_line_content = line_content_iter.strip()
                if stripped_line_content == normalized_match_line:
                    match_count += 1
                    matched_indices.append(idx)

            if match_count == 0:
                self.logger.error(f"Match line not found in file (normalized): '{normalized_match_line}' (original: '{match_line}')")
                return {"success": False, "error": f"Match line not found in file: {match_line}"}
            if match_count > 1:
                self.logger.error(f"Match line is not unique in file (found {match_count} occurrences at indices {matched_indices} for normalized: '{normalized_match_line}') (original: '{match_line}')")
                return {"success": False, "error": f"Match line is not unique in file (found {match_count} occurrences): {match_line}"}
        elif not can_check_duplicates and sudo and force:
            self.logger.warning(f"Proceeding with insert operation on {remote_file} without duplicate check due to sudo and force flags and read failure.")
        elif content is None and not (sudo and force):
            return {"success": False, "error": "Internal error: Content is None without sudo and force."}


        def modify_func(text):
            text_normalized = text.replace('\r\n', '\n')
            lines = text_normalized.splitlines(keepends=True)
            modified = False
            result = []
            
            for line_iter in lines: # Renamed line to avoid conflict
                result.append(line_iter)
                if line_iter.strip() == normalized_match_line and not modified: 
                    for new_line_content in lines_to_insert:
                        result.append(new_line_content + '\n') 
                    modified = True
            
            return _restore_line_endings(text, "".join(result)) if modified else text_normalized

        # On Windows, sudo is not applicable - use the non-sudo path
        is_windows = self.ssh_client.os_type == 'windows'
        if sudo and not is_windows:
            remote_temp_path = f"/tmp/insert_after_{posixpath.basename(remote_file)}_{int(time.time())}"
            try:
                op_result = self._replace_content_sudo(remote_file, remote_temp_path, modify_func,
                                                       sudo=sudo, force=force,
                                                       original_content_for_check=content if can_check_duplicates else None,
                                                       parent_tool=parent_tool)
                if isinstance(op_result, dict) and not op_result.get("success", False):
                    return op_result
                if op_result.get("message") == "No changes needed":
                     return {"success": True, "message": "No changes needed (match line not found or content identical)."}
                return {"success": True, "lines_inserted": len(lines_to_insert)}
            except Exception as e:
                self.logger.error(f"Failed to insert lines in {remote_file}: {e}", exc_info=True)
                return {"success": False, "error": str(e)}
        else: 
            if force: self.logger.warning("force=True has no effect when sudo=False for insert_lines_after_match")
            if content is None:
                 return {"success": False, "error": "Internal error: content is None for non-sudo operation."}
            try:
                modified_content = modify_func(content) 
                if modified_content != content.replace('\r\n', '\n'): 
                    local_temp_fd, local_temp_path = tempfile.mkstemp(text=True)
                    try:
                        with os.fdopen(local_temp_fd, 'w', encoding='utf-8', newline='\n') as f: 
                            f.write(modified_content)
                        self.logger.info(f"Content modified for {remote_file}. Uploading changes.")
                        self.put(local_temp_path, remote_file)
                        return {"success": True, "lines_inserted": len(lines_to_insert)}
                    finally:
                        if os.path.exists(local_temp_path): os.unlink(local_temp_path)
                else:
                    return {"success": True, "message": "No changes needed (match line not found or content identical)."}
            except Exception as e:
                self.logger.error(f"Failed to insert lines in {remote_file}: {e}", exc_info=True)
                return {"success": False, "error": str(e)}

    def delete_line_by_content(self, remote_file: str, match_line: str,
                              sudo: bool = False, force: bool = False,
                              parent_tool: str = 'ssh_file_delete_line_by_content') -> dict:
        """
        Delete a line matching a unique content string (ignoring leading/trailing whitespace).
        """
        self.logger.info(f"Deleting line by content in {remote_file} (sudo={sudo}, force={force})")

        normalized_match_line = match_line.strip()
        
        try:
            with self.ssh_client.open_sftp() as sftp:
                sftp.stat(remote_file)
        except FileNotFoundError:
            return {"success": False, "error": f"File not found: {remote_file}"}
        except Exception as e:
            if not sudo or not force:
                return {"success": False, "error": f"Error accessing file {remote_file}: {str(e)}"}
            self.logger.warning(f"Initial stat failed for {remote_file} but sudo and force are set: {e}")

        # Read the current content - with sudo when the user can't read it and use_sudo is
        # set. If it can't be read at all, fail: never report "success / no changes needed"
        # without having seen the file (it used to, with force=True: the edit was applied
        # to empty text, found nothing, and returned success - 2026-09-28).
        try:
            content = self._read_text_for_edit(remote_file, sudo, parent_tool)
        except SshError as e:
            return {"success": False, "error": str(e)}
        can_check_duplicates = True

        if can_check_duplicates and content is not None:
            file_lines = content.splitlines()
            match_count = 0
            matched_indices = []
            for idx, line_content_iter in enumerate(file_lines): # Renamed line_content to avoid conflict
                stripped_line_content = line_content_iter.strip()
                if stripped_line_content == normalized_match_line:
                    match_count += 1
                    matched_indices.append(idx)
            
            if match_count == 0:
                self.logger.error(f"Match line not found in file (normalized): '{normalized_match_line}' (original: '{match_line}')")
                return {"success": False, "error": f"Match line not found in file: {match_line}"}
            if match_count > 1:
                self.logger.error(f"Match line is not unique in file (found {match_count} occurrences at indices {matched_indices} for normalized: '{normalized_match_line}') (original: '{match_line}')")
                return {"success": False, "error": f"Match line is not unique in file (found {match_count} occurrences): {match_line}"}
        elif not can_check_duplicates and sudo and force:
            self.logger.warning(f"Proceeding with delete operation on {remote_file} without duplicate check due to sudo and force flags and read failure.")
        elif content is None and not (sudo and force):
            return {"success": False, "error": "Internal error: Content is None without sudo and force."}

        
        def modify_func(text):
            text_normalized = text.replace('\r\n', '\n')
            lines = text_normalized.splitlines(keepends=True)
            modified = False
            result = []
            
            for line_iter in lines: # Renamed line to avoid conflict
                if line_iter.strip() == normalized_match_line and not modified: 
                    modified = True 
                else:
                    result.append(line_iter)
            
            return _restore_line_endings(text, "".join(result)) if modified else text_normalized

        # On Windows, sudo is not applicable - use the non-sudo path
        is_windows = self.ssh_client.os_type == 'windows'
        if sudo and not is_windows:
            remote_temp_path = f"/tmp/delete_line_{posixpath.basename(remote_file)}_{int(time.time())}"
            try:
                op_result = self._replace_content_sudo(remote_file, remote_temp_path, modify_func,
                                                       sudo=sudo, force=force,
                                                       original_content_for_check=content if can_check_duplicates else None,
                                                       parent_tool=parent_tool)
                if isinstance(op_result, dict) and not op_result.get("success", False):
                    return op_result
                if op_result.get("message") == "No changes needed":
                     return {"success": True, "message": "No changes needed (match line not found or content identical)."}
                return {"success": True}
            except Exception as e:
                self.logger.error(f"Failed to delete line in {remote_file}: {e}", exc_info=True)
                return {"success": False, "error": str(e)}
        else: 
            if force: self.logger.warning("force=True has no effect when sudo=False for delete_line_by_content")
            if content is None:
                 return {"success": False, "error": "Internal error: content is None for non-sudo operation."}
            try:
                modified_content = modify_func(content) 
                if modified_content != content.replace('\r\n', '\n'): 
                    local_temp_fd, local_temp_path = tempfile.mkstemp(text=True)
                    try:
                        with os.fdopen(local_temp_fd, 'w', encoding='utf-8', newline='\n') as f: 
                            f.write(modified_content)
                        self.logger.info(f"Content modified for {remote_file}. Uploading changes.")
                        self.put(local_temp_path, remote_file)
                        return {"success": True}
                    finally:
                        if os.path.exists(local_temp_path): os.unlink(local_temp_path)
                else:
                    return {"success": True, "message": "No changes needed (match line not found or content identical)."}
            except Exception as e:
                self.logger.error(f"Failed to delete line in {remote_file}: {e}", exc_info=True)
                return {"success": False, "error": str(e)}

    def copy_file(self, source_path: str, destination_path: str, 
                 append_timestamp: bool = False, sudo: bool = False) -> dict:
        """
        Copy a file with optional timestamp appended to the destination.
        
        Args:
            source_path: Source file path
            destination_path: Destination file path
            append_timestamp: Whether to append a timestamp to the destination
            sudo: Whether to use sudo for the operation
            
        Returns:
            Dictionary with operation status
        """
        actual_destination = destination_path
        if append_timestamp:
            timestamp = time.strftime("%Y%m%dT%H%M%S")
            base, ext = posixpath.splitext(destination_path)  # remote POSIX path
            actual_destination = f"{base}.{timestamp}{ext}"
        
        self.logger.info(f"Copying file from {source_path} to {actual_destination} (sudo={sudo})")
        
        try:
            with self.ssh_client.open_sftp() as sftp:
                sftp.stat(source_path) 
        except FileNotFoundError:
            self.logger.error(f"Source file not found: {source_path}")
            return {"success": False, "error": f"Source file not found: {source_path}"}
        except Exception as e: 
            if not sudo:
                self.logger.error(f"Error checking source file {source_path}: {e}")
                return {"success": False, "error": f"Error checking source file: {str(e)}"}
            self.logger.warning(f"Could not stat source file {source_path} (error: {e}), but proceeding with sudo copy.")

        
        if sudo:
            cmd = f"cp {shlex.quote(source_path)} {shlex.quote(actual_destination)}"
            try:
                self.ssh_client.run(cmd, sudo=True) 
                return {
                    "success": True,
                    "copied_to": actual_destination
                }
            except CommandFailed as e: 
                stderr_info = f" Stderr: {e.stderr.strip()}" if hasattr(e, 'stderr') and e.stderr else ""
                error_message = f"sudo cp command failed with exit code {e.exit_code}.{stderr_info}"
                self.logger.error(f"Failed to copy file with sudo: {error_message} (Full exception: {e})")
                return {"success": False, "error": error_message}
            except Exception as e: 
                self.logger.error(f"Failed to copy file with sudo: {e}", exc_info=True)
                return {"success": False, "error": str(e)}
        else:
            local_temp_fd, local_temp_path = tempfile.mkstemp()
            os.close(local_temp_fd) 
            try:
                self.get(source_path, local_temp_path) 
                self.put(local_temp_path, actual_destination) 
                return {
                    "success": True,
                    "copied_to": actual_destination
                }
            except FileNotFoundError: 
                self.logger.error(f"Source file not found during SFTP copy: {source_path}")
                return {"success": False, "error": f"Source file not found: {source_path}"}
            except Exception as e: 
                self.logger.error(f"Failed to copy file via SFTP: {e}", exc_info=True)
                return {"success": False, "error": str(e)}
            finally:
                if os.path.exists(local_temp_path):
                    os.unlink(local_temp_path)

    def _replace_content_sftp(self, remote_file: str, modify_func: Callable[[str], str]) -> dict:
        """
        Internal helper for SFTP-based file modification.
        Downloads, modifies, then uploads. Ensures LF line endings on upload.
        """
        local_temp_fd, local_temp_path = tempfile.mkstemp(text=True)
        os.close(local_temp_fd) 
        self.logger.debug(f"Created local temp file: {local_temp_path}")

        try:
            self.get(remote_file, local_temp_path)
            # newline='' keeps CRLF as-is (text mode would silently turn it into LF)
            with open(local_temp_path, 'r', encoding='utf-8', errors='replace', newline='') as f:
                original_text = f.read() 
                
            modified_text = modify_func(original_text) 

            if modified_text != original_text.replace('\r\n', '\n'):
                self.logger.info(f"Content modified for {remote_file}. Uploading changes.")
                with open(local_temp_path, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(modified_text)
                self.put(local_temp_path, remote_file)
                return {"success": True}
            else:
                self.logger.info(f"Content for {remote_file} not modified by function, skipping upload.")
                return {"success": True, "message": "No changes needed"}

        except Exception as e:
            self.logger.error(f"SFTP file operation failed for {remote_file}: {str(e)}", exc_info=True)
            return {"success": False, "error": str(e)}
        finally:
            if os.path.exists(local_temp_path):
                self.logger.debug(f"Cleaning up local temp file: {local_temp_path}")
                os.unlink(local_temp_path)

    def _replace_content_sudo(self, remote_file: str, remote_temp_path: str,
                            modify_func: Callable[[str], str], sudo: bool, # Added sudo parameter
                            force: bool = False,
                            original_content_for_check: Optional[str] = None,
                            parent_tool: Optional[str] = None) -> dict:
        """
        Internal helper for sudo-based file modification, shared by
        replace_line_by_content/insert_lines_after_match/delete_line_by_content.
        Uses a temporary remote file for atomicity. Ensures LF line endings in the temp file.
        If original_content_for_check is provided, it's used to determine if changes occurred.
        If not (e.g. due to read failure + force), it relies on modify_func applied to "" or actual content.
        parent_tool: name of the actual MCP tool that triggered this (for history labeling) -
        passed through by the caller, since this helper is shared across several tools.
        """
        local_temp_fd, local_temp_path = tempfile.mkstemp(text=True)
        os.close(local_temp_fd)
        self.logger.debug(f"Created local temp file for sudo operation: {local_temp_path}")
        
        try:
            original_text = original_content_for_check
            if original_text is None: 
                try:
                    self.get(remote_file, local_temp_path) 
                    with open(local_temp_path, 'r', encoding='utf-8', errors='replace', newline='') as f:
                        original_text = f.read()  # newline='' keeps CRLF (see _restore_line_endings)
                    self.logger.debug(f"Successfully downloaded original file {remote_file} for sudo op.")
                except Exception as e:
                    self.logger.warning(f"Could not download original {remote_file} for sudo op: {e}.")
                    raise SshError(f"Cannot read original file {remote_file}. Nothing was changed.") from e

            modified_text = modify_func(original_text) 

            if modified_text == original_text.replace('\r\n', '\n'):
                self.logger.info(f"Content for {remote_file} not modified by function, skipping sudo replacement.")
                return {"success": True, "message": "No changes needed"}

            self.logger.info(f"Content modified for {remote_file}. Proceeding with sudo replacement.")
            with open(local_temp_path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(modified_text)

            self.put(local_temp_path, remote_temp_path) 

            perms = owner = group = None
            if not (force and original_text == "" and original_content_for_check is None):
                stat_cmd = self._cmd_stat_permissions(remote_file)
                try:
                    stat_handle = self.ssh_client.run(stat_cmd, io_timeout=10, sudo=False,
                                                       origin='tool_internal', parent_tool=parent_tool)
                    stat_output = stat_handle.get_full_output().strip() 
                    parts = stat_output.split()
                    if len(parts) == 3:
                        perms, owner, group = parts
                        self.logger.debug(f"Got permissions for {remote_file}: {perms} {owner}:{group}")
                    else:
                        self.logger.warning(f"Unexpected output from stat command for {remote_file}: '{stat_output}'. Cannot restore permissions/owner.")
                except Exception as stat_err: 
                    self.logger.warning(f"Could not get permissions/owner for {remote_file} (error: {stat_err}). Using defaults if any, or system defaults.")

            mv_cmd = f"mv {shlex.quote(remote_temp_path)} {shlex.quote(remote_file)}"
            self.logger.info(f"Executing sudo mv: {mv_cmd}")
            self.ssh_client.run(mv_cmd, sudo=True, origin='tool_internal', parent_tool=parent_tool)

            if owner and group:
                chown_cmd = f"chown {owner}:{group} {shlex.quote(remote_file)}"
                try:
                    self.logger.info(f"Executing sudo chown: {chown_cmd}")
                    self.ssh_client.run(chown_cmd, sudo=True, origin='tool_internal', parent_tool=parent_tool)
                except Exception as chown_err: 
                    self.logger.warning(f"Failed to sudo chown {remote_file} to {owner}:{group}: {chown_err}")
            if perms:
                chmod_cmd = f"chmod {perms} {shlex.quote(remote_file)}"
                try:
                    self.logger.info(f"Executing sudo chmod: {chmod_cmd}")
                    self.ssh_client.run(chmod_cmd, sudo=True, origin='tool_internal', parent_tool=parent_tool)
                except Exception as chmod_err: 
                    self.logger.warning(f"Failed to sudo chmod {remote_file} to {perms}: {chmod_err}")

            self.logger.info(f"Successfully replaced {remote_file} using sudo.")
            return {"success": True}

        except ValueError as e: 
            self.logger.error(f"Modification function failed for {remote_file}: {str(e)}")
            return {"success": False, "error": f"Modification logic failed: {str(e)}"}
        except CommandFailed as e:
            stderr_info = f" Stderr: {e.stderr.strip()}" if hasattr(e, 'stderr') and e.stderr else ""
            error_message = f"Sudo file operation (mv/chown/chmod/stat) failed with exit code {e.exit_code}.{stderr_info}"
            self.logger.error(f"{error_message} (Full exception: {e})")
            return {"success": False, "error": error_message}
        except SshError as e: 
            self.logger.error(f"SshError during sudo file operation for {remote_file}: {str(e)}", exc_info=True)
            return {"success": False, "error": f"SSH operation failed: {str(e)}"}
        except Exception as e: 
            self.logger.error(f"Unexpected error during sudo file operation for {remote_file}: {str(e)}", exc_info=True)
            return {"success": False, "error": f"An unexpected error occurred: {str(e)}"}
        finally:
            if os.path.exists(local_temp_path):
                self.logger.debug(f"Cleaning up local temp file: {local_temp_path}")
                os.unlink(local_temp_path)
            
            try:
                self.logger.debug(f"Attempting to clean up remote temp file: {remote_temp_path}")
                if remote_temp_path:
                    self.ssh_client.run(f"rm -f {shlex.quote(remote_temp_path)}", io_timeout=10, runtime_timeout=15, sudo=False,
                                         origin='tool_internal', parent_tool=parent_tool)
            except Exception as cleanup_err:
                self.logger.warning(f"Failed to cleanup remote temp file {remote_temp_path} (non-sudo): {cleanup_err}. Attempting with sudo if main op was sudo.")
                if sudo and remote_temp_path: # Now 'sudo' is correctly defined in this scope
                    try:
                        self.ssh_client.run(f"rm -f {shlex.quote(remote_temp_path)}", io_timeout=10, runtime_timeout=15, sudo=True,
                                             origin='tool_internal', parent_tool=parent_tool)
                    except Exception as sudo_cleanup_err:
                         self.logger.error(f"Failed to cleanup remote temp file {remote_temp_path} even with sudo: {sudo_cleanup_err}")


class SshFileOperations_Linux(SshFileOperations):
    """Linux implementation of file operations using GNU coreutils."""

    def _cmd_stat_permissions(self, path: str) -> str:
        """Return stat command for permissions, uid, gid."""
        return f"stat -c '%a %u %g' {shlex.quote(path)}"


class SshFileOperations_Mac(SshFileOperations):
    """macOS implementation of file operations using BSD coreutils."""

    def _cmd_stat_permissions(self, path: str) -> str:
        """Return stat command for permissions, uid, gid (BSD stat)."""
        # BSD stat: %Lp=perms(octal without leading zero), %u=uid, %g=gid
        return f"stat -f '%Lp %u %g' {shlex.quote(path)}"


class SshFileOperations_Win(SshFileOperations):
    """Windows implementation of file operations using PowerShell."""

    def _cmd_stat_permissions(self, path: str) -> str:
        """Return PowerShell command for permissions info.

        Windows doesn't have Unix-style permissions, so we return:
        - Placeholder '0' for permissions (ACLs are different)
        - Owner SID/name as uid
        - 'unknown' as gid (Windows doesn't have groups the same way)
        """
        ps_path = path.replace("'", "''")
        # Output format: perms uid gid (we use 0 for perms, owner for uid, unknown for gid)
        script = (
            f"$acl = Get-Acl -Path '{ps_path}' -ErrorAction SilentlyContinue; "
            'if ($acl) { Write-Output "0 $($acl.Owner) unknown" } else { Write-Output "0 unknown unknown" }'
        )
        return powershell_encoded_command(script)

    def find_lines_with_pattern(self, remote_file: str, pattern: str,
                               regex: bool = False, sudo: bool = False) -> dict:
        """
        Search for a pattern in a remote file, via SFTP read + local Python matching
        (not PowerShell/Select-String) - shelling out and reading the result through
        the normal command-execution stdout path would decode Windows' OEM console
        code page bytes as UTF-8, corrupting any non-ASCII matched line content
        (verified live: "café" came back as "cafǸ"). Reading the whole file via SFTP
        first sidesteps the console entirely, same reasoning as ssh_file_read.

        Regex flavor is now Python's `re` (previously .NET, via Select-String) -
        update any docs/callers relying on the old .NET-specific syntax.
        """
        self.logger.info(f"Searching for pattern '{pattern}' in {remote_file} (regex={regex}, sudo={sudo})")

        try:
            content = self.read_file(remote_file)
        except SshError as e:
            self.logger.error(f"Failed to read {remote_file} for pattern search: {e}")
            return {"total_matches": 0, "matches": [], "error": str(e)}

        try:
            compiled_pattern = re.compile(pattern) if regex else None
        except re.error as e:
            return {"total_matches": 0, "matches": [], "error": f"Invalid regex pattern: {e}"}

        matches = []
        for line_num, line in enumerate(content.splitlines(), start=1):
            is_match = compiled_pattern.search(line) is not None if regex else pattern in line
            if is_match:
                matches.append({"line_number": line_num, "content": line})

        return {
            "total_matches": len(matches),
            "matches": matches
        }

    def get_context_around_line(self, remote_file: str, match_line: str,
                               context: int = 3, sudo: bool = False) -> dict:
        """
        Get lines before and after a line that matches exactly, via SFTP read +
        local Python matching (see find_lines_with_pattern for why - same Windows
        console-encoding corruption this avoids).
        """
        self.logger.info(f"Getting context around line in {remote_file} (context={context}, sudo={sudo})")

        # First find the exact line number
        find_result = self.find_lines_with_pattern(remote_file, match_line, regex=False, sudo=sudo)

        if 'error' in find_result:
            return {"match_found": False, "error": find_result['error']}

        if find_result["total_matches"] == 0:
            return {"match_found": False, "error": "Match line not found in file"}

        if find_result["total_matches"] > 1:
            return {"match_found": False, "error": "Multiple matches found for the line", "matches": find_result["matches"]}

        match_line_number = find_result["matches"][0]["line_number"]

        start_line = max(1, match_line_number - context)
        end_line = match_line_number + context

        try:
            content = self.read_file(remote_file)
        except SshError as e:
            self.logger.error(f"Failed to read {remote_file} for context: {e}")
            return {"match_found": False, "error": str(e)}

        all_lines = content.splitlines()
        context_block = [
            {"line_number": i, "content": all_lines[i - 1]}
            for i in range(start_line, min(end_line, len(all_lines)) + 1)
        ]

        return {
            "match_found": True,
            "match_line_number": match_line_number,
            "context_block": context_block
        }

    def mkdir(self, path: str, sudo: bool = False, mode: int = 0o755) -> None:
        """Create a remote directory on Windows using PowerShell."""
        self.logger.info(f"Creating directory {path} (sudo={sudo}, mode={mode:o})")
        ps_path = path.replace("'", "''")
        cmd = powershell_encoded_command(f"New-Item -Path '{ps_path}' -ItemType Directory -Force -ErrorAction Stop")
        self.ssh_client.run(cmd)

    def rmdir(self, path: str, sudo: bool = False, recursive: bool = False) -> None:
        """Remove a remote directory on Windows using PowerShell."""
        self.logger.info(f"Removing directory {path} (sudo={sudo}, recursive={recursive})")
        ps_path = path.replace("'", "''")

        # On Windows, Remove-Item without -Recurse hangs on non-empty directories.
        # Check first and fail fast if directory is not empty.
        if not recursive:
            check_cmd = powershell_encoded_command(f"(Get-ChildItem -Path '{ps_path}' -Force -ErrorAction Stop | Measure-Object).Count")
            handle = self.ssh_client.run(check_cmd)
            output = handle.get_full_output().strip()
            count = int(output)
            if count > 0:
                raise SshError(f"Directory '{path}' is not empty. Use recursive=True to remove non-empty directories.")

        recurse_flag = "-Recurse" if recursive else ""
        cmd = powershell_encoded_command(f"Remove-Item -Path '{ps_path}' {recurse_flag} -Force -ErrorAction Stop")
        self.ssh_client.run(cmd)

    def copy_file(self, source_path: str, destination_path: str,
                 append_timestamp: bool = False, sudo: bool = False) -> dict:
        """Copy a file on Windows using PowerShell."""
        actual_destination = destination_path
        if append_timestamp:
            import time as time_module
            timestamp = time_module.strftime("%Y%m%dT%H%M%S")
            base, ext = ntpath.splitext(destination_path)  # remote Windows path, on any client
            actual_destination = f"{base}.{timestamp}{ext}"

        self.logger.info(f"Copying file from {source_path} to {actual_destination} (sudo={sudo})")

        ps_source = source_path.replace("'", "''")
        ps_dest = actual_destination.replace("'", "''")
        cmd = powershell_encoded_command(f"Copy-Item -Path '{ps_source}' -Destination '{ps_dest}' -Force -ErrorAction Stop")

        try:
            self.ssh_client.run(cmd)
            return {"success": True, "copied_to": actual_destination}
        except Exception as e:
            self.logger.error(f"Failed to copy file: {e}", exc_info=True)
            return {"success": False, "error": str(e)}

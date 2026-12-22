"""extract_local_archive (used by ssh_dir_transfer downloads) must never write
outside the destination directory on the local machine, whatever the archive
from the remote host contains: '..' paths, absolute paths, Windows drive paths,
or links pointing out of the destination ("zip slip" / tar path traversal).
No SSH host needed."""
import io
import os
import tarfile
import zipfile

import pytest

from cygnus_ssh_mcp.models import SshError
from cygnus_ssh_mcp.ops import file as file_ops


def _tar(path, members):
    """members: list of (name, kind, payload) - kind is 'file', 'dir', 'symlink', 'hardlink'."""
    with tarfile.open(path, "w:gz") as tar:
        for name, kind, payload in members:
            info = tarfile.TarInfo(name)
            if kind == "file":
                data = payload.encode()
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            elif kind == "dir":
                info.type = tarfile.DIRTYPE
                # TarInfo's default mode 0o644 gives a folder nobody can enter, where the
                # Python in use applies a folder's mode (3.11 on Debian does)
                info.mode = 0o755
                tar.addfile(info)
            elif kind == "symlink":
                info.type = tarfile.SYMTYPE
                info.linkname = payload
                tar.addfile(info)
            elif kind == "hardlink":
                info.type = tarfile.LNKTYPE
                info.linkname = payload
                tar.addfile(info)
    return str(path)


def _zip(path, names):
    with zipfile.ZipFile(path, "w") as zf:
        for name in names:
            # writestr with a ZipInfo keeps the name exactly as given (no sanitising).
            zf.writestr(zipfile.ZipInfo(name), "x")
    return str(path)


@pytest.fixture
def dest(tmp_path):
    d = tmp_path / "work" / "dest"
    d.mkdir(parents=True)
    return d


def _nothing_outside(tmp_path, dest):
    outside = [p for p in (tmp_path / "work").rglob("*") if dest not in p.parents and p != dest]
    return outside == [] and not (tmp_path / "evil.txt").exists()


def test_normal_tar_extracts(tmp_path, dest):
    arc = _tar(tmp_path / "ok.tar.gz", [("top", "dir", None), ("top/a.txt", "file", "hello"),
                                        ("top/link", "symlink", "a.txt")])
    result = file_ops.extract_local_archive(arc, str(dest), "tar.gz")
    assert result["success"]
    assert (dest / "top" / "a.txt").read_text() == "hello"


def test_normal_zip_extracts_including_backslash_paths(tmp_path, dest):
    arc = _zip(tmp_path / "ok.zip", ["top/", "top/a.txt", "top\\sub\\b.txt"])
    file_ops.extract_local_archive(arc, str(dest), "zip")
    assert (dest / "top" / "a.txt").exists()
    assert (dest / "top" / "sub" / "b.txt").exists()


@pytest.mark.parametrize("members", [
    [("../evil.txt", "file", "x")],
    [("top/../../evil.txt", "file", "x")],
    [("/tmp/cygnus_abs_evil.txt", "file", "x")],
    [("top/escape", "symlink", "../../evil.txt")],
    [("top/escape", "symlink", "/etc/passwd")],
    [("top/hl", "hardlink", "../../evil.txt")],
])
def test_tar_traversal_refused(tmp_path, dest, members):
    arc = _tar(tmp_path / "bad.tar.gz", members)
    with pytest.raises(SshError):
        file_ops.extract_local_archive(arc, str(dest), "tar.gz")
    assert _nothing_outside(tmp_path, dest)
    assert not os.path.exists("/tmp/cygnus_abs_evil.txt")


@pytest.mark.parametrize("name", [
    "../evil.txt",
    "top/../../evil.txt",
    "..\\evil.txt",
    "/tmp/cygnus_abs_evil.txt",
    "C:/cygnus_abs_evil.txt",
    "C:\\cygnus_abs_evil.txt",
])
def test_zip_traversal_refused(tmp_path, dest, name):
    arc = _zip(tmp_path / "bad.zip", ["top/ok.txt", name])
    with pytest.raises(SshError, match="outside"):
        file_ops.extract_local_archive(arc, str(dest), "zip")
    assert _nothing_outside(tmp_path, dest)
    # Refused before anything was written.
    assert not (dest / "top" / "ok.txt").exists()


def test_tar_fallback_without_data_filter(tmp_path, dest, monkeypatch):
    """Pythons before 3.10.12/3.11.4 have no tarfile.data_filter; the manual check applies."""
    monkeypatch.delattr(tarfile, "data_filter", raising=False)
    ok = _tar(tmp_path / "ok.tar.gz", [("top/a.txt", "file", "hi"), ("top/l", "symlink", "a.txt")])
    file_ops.extract_local_archive(ok, str(dest), "tar.gz")
    assert (dest / "top" / "a.txt").read_text() == "hi"
    bad = _tar(tmp_path / "bad.tar.gz", [("top/x", "symlink", "../../evil.txt")])
    with pytest.raises(SshError, match="outside"):
        file_ops.extract_local_archive(bad, str(dest / "second"), "tar.gz")

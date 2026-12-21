"""Line endings of transferred text files.

A file edited on Windows (or checked out by git with autocrlf) has CRLF line endings; on
a Linux host that breaks shell scripts ("bad interpreter: /bin/sh^M") and many config
files. The transfer tools can convert on the way, and warn when they were not asked to.
"""
import os

_SNIFF_BYTES = 65536


def sniff(path):
    """'binary', 'crlf', 'lf', 'mixed' or 'none' (no line breaks), from the first 64 KB.
    A NUL byte means binary - that also covers UTF-16 text, which is left alone."""
    with open(path, 'rb') as f:
        head = f.read(_SNIFF_BYTES)
    if b'\0' in head:
        return 'binary'
    crlf = head.count(b'\r\n')
    lf = head.count(b'\n') - crlf
    if crlf and lf:
        return 'mixed'
    if crlf:
        return 'crlf'
    return 'lf' if lf else 'none'


def convert_file(src, dst, to):
    """Write `src` to `dst` with every line ending as `to` ('lf' or 'crlf'). Returns the
    number of line endings that changed. The caller has checked the file is text."""
    with open(src, 'rb') as f:
        data = f.read()
    crlf_before = data.count(b'\r\n')
    lf_before = data.count(b'\n') - crlf_before
    data = data.replace(b'\r\n', b'\n')
    if to == 'crlf':
        data = data.replace(b'\n', b'\r\n')
    with open(dst, 'wb') as f:
        f.write(data)
    return crlf_before if to == 'lf' else lf_before


def count_crlf_text_files(root, limit=5000):
    """(number of text files with CRLF under `root`, up to three example relative paths,
    whether the scan stopped at `limit` files)."""
    found, examples, seen = 0, [], 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            seen += 1
            if seen > limit:
                return found, examples, True
            path = os.path.join(dirpath, name)
            try:
                kind = sniff(path)
            except OSError:
                continue
            if kind in ('crlf', 'mixed'):
                found += 1
                if len(examples) < 3:
                    examples.append(os.path.relpath(path, root).replace(os.sep, '/'))
    return found, examples, False

"""Unpack uploaded archives (zip and tar) into a destination directory."""
import os
import tarfile
import zipfile


class UnsafeArchive(Exception):
    """The archive contains an entry that must not be extracted."""


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _extract_zip(archive_path, dest):
    created = []
    with zipfile.ZipFile(archive_path) as zf:
        for info in zf.infolist():
            target = os.path.join(dest, info.filename)
            if info.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            _write(target, zf.read(info))
            created.append(os.path.relpath(target, dest))
    return created


def _extract_tar(archive_path, dest):
    created = []
    with tarfile.open(archive_path) as tf:
        for m in tf:
            target = os.path.join(dest, m.name)
            if m.isdir():
                os.makedirs(target, exist_ok=True)
            elif m.isreg():
                _write(target, tf.extractfile(m).read())
                created.append(os.path.relpath(target, dest))
            elif m.issym():
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.lexists(target):
                    os.remove(target)
                os.symlink(m.linkname, target)
                created.append(os.path.relpath(target, dest))
            elif m.islnk():
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.lexists(target):
                    os.remove(target)
                os.link(os.path.join(dest, m.linkname), target)
                created.append(os.path.relpath(target, dest))
            # anything else is skipped
    return created


def extract(archive_path, dest):
    """Extract archive_path into dest; return the sorted relative paths of what was created."""
    os.makedirs(dest, exist_ok=True)
    name = archive_path.lower()
    if name.endswith(".zip"):
        created = _extract_zip(archive_path, dest)
    elif name.endswith((".tar", ".tar.gz", ".tgz")):
        created = _extract_tar(archive_path, dest)
    else:
        raise ValueError("unsupported archive type: %s" % archive_path)
    return sorted(set(p.replace(os.sep, "/") for p in created))

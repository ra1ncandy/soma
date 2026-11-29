"""Unpack uploaded archives (zip and tar) into a destination directory."""
import os
import stat
import tarfile
import zipfile


class UnsafeArchive(Exception):
    """The archive contains an entry that must not be extracted."""


def _fold(name, base=()):
    """Fold name (relative to the directory `base`, a tuple of parts) into a tuple of parts."""
    if "\0" in name or name.startswith("/"):
        raise UnsafeArchive("bad name %r" % name)
    parts = list(base)
    floor = 0
    for seg in name.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if len(parts) <= floor:
                raise UnsafeArchive("name escapes the destination: %r" % name)
            parts.pop()
        else:
            parts.append(seg)
    return tuple(parts)


def _plan_zip(zf):
    plan = []
    for info in zf.infolist():
        parts = _fold(info.filename)
        if (info.external_attr >> 16) & 0o170000 == stat.S_IFLNK:
            raise UnsafeArchive("symlink in zip: %r" % info.filename)
        if info.is_dir() or info.filename.endswith("/"):
            plan.append(("dir", parts, info))
        else:
            if not parts:
                raise UnsafeArchive("file without a name")
            plan.append(("file", parts, info))
    return plan


def _plan_tar(tf):
    plan = []
    symlinks = set()
    files = set()
    for m in tf:
        parts = _fold(m.name)
        for i in range(1, len(parts)):
            if parts[:i] in symlinks:
                raise UnsafeArchive("entry passes through a symlink: %r" % m.name)
        if m.isdir():
            plan.append(("dir", parts, m))
            continue
        if not parts:
            raise UnsafeArchive("entry without a name")
        if m.isreg():
            plan.append(("file", parts, m))
            files.add(parts)
        elif m.issym() or m.islnk():
            raise UnsafeArchive("links not supported")
        elif m.issym():
            if m.linkname.startswith("/") or "\0" in m.linkname:
                raise UnsafeArchive("absolute symlink target")
            _fold(m.linkname, parts[:-1])
            plan.append(("sym", parts, m))
            symlinks.add(parts)
        elif m.islnk():
            target = _fold(m.linkname)
            if target not in files:
                raise UnsafeArchive("hardlink to something that is not an earlier file")
            plan.append(("hard", parts, m))
            files.add(parts)
        else:
            raise UnsafeArchive("unsupported entry type for %r" % m.name)
    return plan


def _clear(path):
    if os.path.lexists(path) and not os.path.isdir(path):
        os.remove(path)


def extract(archive_path, dest):
    """Extract archive_path into dest; return the sorted relative paths of what was created."""
    name = archive_path.lower()
    created = []
    if name.endswith(".zip"):
        opener = lambda: zipfile.ZipFile(archive_path)
        planner = _plan_zip
    elif name.endswith((".tar", ".tar.gz", ".tgz")):
        opener = lambda: tarfile.open(archive_path)
        planner = _plan_tar
    else:
        raise ValueError("unsupported archive type: %s" % archive_path)
    dest = os.path.abspath(dest)
    with opener() as arc:
        plan = planner(arc)
        os.makedirs(dest, exist_ok=True)
        for kind, parts, entry in plan:
            target = os.path.join(dest, *parts) if parts else dest
            if kind == "dir":
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            _clear(target)
            if kind == "file":
                if isinstance(arc, zipfile.ZipFile):
                    data = arc.read(entry)
                else:
                    data = arc.extractfile(entry).read()
                with open(target, "wb") as f:
                    f.write(data)
            elif kind == "sym":
                os.symlink(entry.linkname, target)
            else:
                os.link(os.path.join(dest, *_fold(entry.linkname)), target)
            created.append("/".join(parts))
    return sorted(set(created))

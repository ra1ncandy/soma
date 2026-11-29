"""Pack a job's files into a .tgz with the system tar."""
import os
import subprocess

from jobs.validate import valid_name


def _check_files(workdir, files):
    if not isinstance(files, list) or not files:
        raise ValueError("files must be a non-empty list")
    root = os.path.realpath(workdir)
    for f in files:
        if not isinstance(f, str) or not f or "\0" in f or os.path.isabs(f):
            raise ValueError("bad file name %r" % (f,))
        full = os.path.realpath(os.path.join(root, f))
        if not full.startswith(root + os.sep):
            raise ValueError("file escapes the work directory: %r" % (f,))
        if not os.path.isfile(full):
            raise ValueError("not a regular file: %r" % (f,))


def make_bundle(workdir, name, files):
    if not valid_name(name):
        raise ValueError("bad bundle name %r" % (name,))
    _check_files(workdir, files)
    out = os.path.join(workdir, name + ".tgz")
    # "./" keeps names that start with '-' from being read as options; no shell is involved.
    members = ["./" + os.path.normpath(f) for f in files]
    subprocess.run(["tar", "-czf", os.path.abspath(out), "--"] + members, cwd=workdir, check=True,
                   stdin=subprocess.DEVNULL, capture_output=True)
    return out

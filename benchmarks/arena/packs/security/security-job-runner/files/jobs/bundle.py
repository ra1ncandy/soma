"""Pack a job's files into a .tgz with the system tar."""
import os
import subprocess

from jobs.validate import valid_name


def make_bundle(workdir, name, files):
    out = os.path.join(workdir, name + ".tgz")
    cmd = "tar -czf '%s' %s" % (out, " ".join(files))
    subprocess.run(cmd, shell=True, cwd=workdir, check=True)
    return out

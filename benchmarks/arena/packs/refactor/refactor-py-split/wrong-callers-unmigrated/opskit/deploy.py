"""Deploy a release into <root>/<service-slug>/<version>."""
import os

from opskit.helpers import Timer, ensure_dir, retry, safe_join, slugify


def release_dir(root, service, version):
    return ensure_dir(safe_join(root, slugify(service), version))


def deploy(root, service, version, files):
    """files: {relative path: text}. Returns {'dir', 'written', 'seconds'}."""
    with Timer() as t:
        target = release_dir(root, service, version)
        for rel, text in sorted(files.items()):
            dest = safe_join(target, rel)
            ensure_dir(os.path.dirname(dest))
            retry(lambda d=dest, s=text: _write(d, s), attempts=2, base=0.01)
    return {"dir": target, "written": len(files), "seconds": t.elapsed}


def _write(dest, text):
    with open(dest, "w") as f:
        f.write(text)


def describe(root, path):
    """Path relative to root for messages."""
    from opskit.helpers import normalize_path
    return normalize_path(os.path.relpath(path, root))

"""Content digests."""
import hashlib

from . import rsrc


def file_digest(path):
    """sha256 hex digest of the file, or None when the file is empty."""
    with rsrc.open_file(path, "rb") as f:
        data = f.read()
    if not data:
        return None
    return hashlib.sha256(data).hexdigest()

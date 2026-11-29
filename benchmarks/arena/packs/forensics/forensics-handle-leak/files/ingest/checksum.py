"""Content digests."""
import hashlib

from . import rsrc


def file_digest(path):
    """sha256 hex digest of the file, or None when the file is empty."""
    f = rsrc.open_file(path, "rb")
    data = f.read()
    if not data:
        return None
    digest = hashlib.sha256(data).hexdigest()
    f.close()
    return digest

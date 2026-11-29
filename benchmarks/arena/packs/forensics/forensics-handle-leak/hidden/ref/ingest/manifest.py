"""Manifest files: JSON objects with a "files" list."""
import json
import os

from . import rsrc


class ManifestError(Exception):
    pass


def load_manifest(path):
    with rsrc.open_file(path) as f:
        text = f.read()
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ManifestError("%s: invalid JSON (%s)" % (os.path.basename(path), e))
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise ManifestError("%s: no files list" % os.path.basename(path))
    return data

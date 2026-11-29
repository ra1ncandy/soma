"""Core of a tiny static file server: map request paths to files, and store uploads."""
import os
from urllib.parse import unquote


class Forbidden(Exception):
    """The request path points outside the document root."""


class NotFound(Exception):
    """No such file under the document root."""


def _strip_query(url_path):
    return url_path.split("#", 1)[0].split("?", 1)[0]


def resolve(root, url_path):
    """Return the absolute path of the file that url_path names under root."""
    path = _strip_query(url_path)
    if ".." in path.split("/"):
        raise Forbidden(url_path)
    rel = unquote(path)
    if rel.startswith("/"):
        rel = rel[1:]
    full = os.path.join(root, rel)
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    if not os.path.isfile(full):
        raise NotFound(url_path)
    return full


def handle(root, url_path):
    """Return (status, body) for a GET of url_path."""
    try:
        full = resolve(root, url_path)
    except Forbidden:
        return 403, b"forbidden"
    except NotFound:
        return 404, b"not found"
    with open(full, "rb") as f:
        return 200, f.read()


def save_upload(root, url_path, data):
    """Store data at the path named by url_path under root; return the absolute path written."""
    name = unquote(_strip_query(url_path)).replace("../", "")
    if name.startswith("/"):
        name = name[1:]
    target = os.path.join(root, name)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(data)
    return target

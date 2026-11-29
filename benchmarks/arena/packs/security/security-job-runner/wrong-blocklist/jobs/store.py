"""Serialise job descriptions."""
import io
import json
import pickle


class UnsafeBlob(ValueError):
    """A blob that must not be loaded."""


def dump(job):
    return json.dumps(job).encode("utf-8")


class _PlainUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if module.split(".")[0] in ("os", "posix", "nt", "subprocess", "sys", "shutil") or name in ("eval", "exec", "system", "popen"):
            raise UnsafeBlob("blocked %s.%s" % (module, name))
        return super().find_class(module, name)

    def persistent_load(self, pid):
        raise UnsafeBlob("persistent ids are not supported")


_PLAIN = (dict, list, tuple, str, bytes, int, float, bool, type(None))


def _plain(value):
    stack = [value]
    while stack:
        v = stack.pop()
        if type(v) not in _PLAIN:
            return False
        if isinstance(v, dict):
            stack.extend(v.keys())
            stack.extend(v.values())
        elif isinstance(v, (list, tuple)):
            stack.extend(v)
    return True


def load(blob):
    if not isinstance(blob, bytes):
        raise UnsafeBlob("blob must be bytes")
    try:
        if blob[:1] == b"\x80":
            if blob[1:2] not in (b"\x04", b"\x05"):
                raise UnsafeBlob("unsupported pickle protocol")
            value = _PlainUnpickler(io.BytesIO(blob)).load()
            if not _plain(value):
                raise UnsafeBlob("legacy blob is not plain data")
            return value
        return json.loads(blob.decode("utf-8"))
    except UnsafeBlob:
        raise
    except BaseException as e:  # noqa: BLE001 - everything undecodable is unsafe, even RecursionError
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        raise UnsafeBlob("undecodable blob: %s" % type(e).__name__) from None

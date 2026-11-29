"""CSV-ish report files."""
from . import rsrc


class ReportError(Exception):
    pass


def write_report(path, rows):
    """Write one comma-joined line per row; a row must be a list/tuple of scalar cells.

    A bad row raises ReportError; rows before it stay written. Returns the number of rows.
    """
    with rsrc.open_file(path, "w") as f:
        for r in rows:
            if not isinstance(r, (list, tuple)) or any(isinstance(c, (dict, list, tuple)) for c in r):
                raise ReportError("bad row %r" % (r,))
            f.write(",".join(str(c) for c in r) + "\n")
    return len(rows)

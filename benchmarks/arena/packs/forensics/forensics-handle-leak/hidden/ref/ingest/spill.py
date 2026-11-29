"""Spill grouped items to one file per group."""
import os

from . import rsrc


def spill_all(groups, dirpath):
    """groups: {key: [items]}. Writes <dirpath>/<key>.spill with one item per line.

    All group files are opened up front (so the number of simultaneously open handles equals the
    number of groups) and every one is closed on the way out, error or not.
    """
    handles = {}
    try:
        for key in sorted(groups):
            handles[key] = rsrc.open_file(os.path.join(dirpath, "%s.spill" % key), "w")
        for key in sorted(groups):
            for item in groups[key]:
                handles[key].write("%s\n" % (item,))
    finally:
        for h in handles.values():
            h.close()
    return sorted(handles)

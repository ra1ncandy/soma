"""The ingest run: manifests -> digests -> report + spill files."""
import os

from .audit import audit
from .checksum import file_digest
from .manifest import ManifestError, load_manifest
from .reports import write_report
from .spill import spill_all


def run(indir, outdir):
    """indir has manifests/*.json and data/<file>. Returns a summary dict."""
    os.makedirs(outdir, exist_ok=True)
    summary = {"ok": 0, "bad": 0, "empty_files": 0}
    for name in sorted(os.listdir(os.path.join(indir, "manifests"))):
        try:
            m = load_manifest(os.path.join(indir, "manifests", name))
        except ManifestError:
            audit("bad manifest %s" % name)
            summary["bad"] += 1
            continue
        rows = []
        for fname in m["files"]:
            d = file_digest(os.path.join(indir, "data", fname))
            if d is None:
                summary["empty_files"] += 1
                d = "-"
            rows.append((fname, d))
        write_report(os.path.join(outdir, name[:-5] + ".csv"), rows)
        groups = {}
        for fname, d in rows:
            groups.setdefault(d[0], []).append(fname)
        spill_all(groups, outdir)
        summary["ok"] += 1
    return summary
